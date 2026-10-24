import { execFile } from "node:child_process";
import { readFile, statfs } from "node:fs/promises";
import { basename, dirname, join } from "node:path";
import type { History, HistoryRange, HistoryStep, ProtoMetrics, Sample, ServerMetrics } from "../shared/metrics.ts";
import type { MetricsStore } from "./metrics-store.ts";
import type { DiskUse } from "../shared/docker.ts";

// The metrics are read directly, never through the nebula CLI, which only carries the actions
// (spec #42): the server from /proc, the Protos from docker stats, as dev, in the docker group.

/**
 * The label Docker Compose gives each container: the folder of its project. A Proto is a folder of
 * the folder of the Protos, whatever the name of its project (name: in its compose file).
 */
const FOLDER_LABEL = "com.docker.compose.project.working_dir";
/** Loopback, and the interfaces of Docker and WireGuard: their traffic also crosses a real interface. */
const VIRTUAL_INTERFACES = /^(lo|docker\d*|br-|veth|wg)/;

export interface Metrics {
  /** Calls the listener with the last sample at once, if any, then with each new one, until unsubscribed. */
  subscribe(listener: (sample: Sample) => void): () => void;
  /** The history of a range up to now; by steps aligned on the clock when a step is given. */
  history(range: HistoryRange, step?: HistoryStep | null): History;
}

export interface Sampler extends Metrics {
  /**
   * Reads the server and the Protos, stores the sample and sends it to the listeners. Rates need two
   * readings: the very first one only reads the counters, and gives null.
   */
  sample(): Promise<Sample | null>;
  /** Samples now, then every intervalMs. */
  start(): void;
  stop(): void;
}

export interface SamplerOptions {
  store: MetricsStore;
  /** /proc, elsewhere for the tests. */
  procDir?: string;
  /** The filesystem whose use is the disk of the server. */
  diskPath?: string;
  docker?: string;
  /** The folder of the Protos (nebula_cli role): only their containers count. */
  protosDir?: string;
  now?: () => number;
  intervalMs?: number;
}

/** What /proc counts since the boot: the rates are their differences between two readings. */
interface Counters {
  at: number;
  cpuBusy: number;
  cpuTotal: number;
  received: number;
  sent: number;
}

export function createSampler({
  store,
  procDir = "/proc",
  diskPath = "/",
  docker = "docker",
  protosDir = "/home/dev/protos",
  now = Date.now,
  intervalMs = 60 * 1000,
}: SamplerOptions): Sampler {
  const listeners = new Set<(sample: Sample) => void>();
  let last = store.latest();
  let previous: Counters | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let running = false;

  async function sample(): Promise<Sample | null> {
    const at = now();
    const [cpu, memory, network, disk, uptime] = await Promise.all([
      readCpu(procDir),
      readMemory(procDir),
      readNetwork(procDir),
      readDisk(diskPath),
      readUptime(procDir),
    ]);
    const counters = { at, cpuBusy: cpu.busy, cpuTotal: cpu.total, received: network.received, sent: network.sent };
    const before = previous;
    previous = counters;
    if (!before) return null;
    const protos = await readProtos(docker, protosDir, cpu.cores);

    const seconds = (at - before.at) / 1000;
    const rate = (current: number, past: number) => (seconds > 0 ? Math.max(current - past, 0) / seconds : 0);
    const cpuTotal = counters.cpuTotal - before.cpuTotal;
    const server: ServerMetrics = {
      cpu: cpuTotal > 0 ? Math.min(Math.max((counters.cpuBusy - before.cpuBusy) / cpuTotal, 0), 1) : 0,
      memoryUsed: memory.total - memory.available,
      memoryTotal: memory.total,
      diskUsed: disk.used,
      diskTotal: disk.total,
      networkReceived: rate(counters.received, before.received),
      networkSent: rate(counters.sent, before.sent),
    };
    const result: Sample = { at, server, ...protos, uptime };
    store.record(result);
    last = result;
    for (const listener of listeners) listener(result);
    return result;
  }

  async function tick() {
    try {
      await sample();
    } catch (error) {
      console.error("Cannot sample the metrics:", error);
    }
    // The next sample waits for this one: docker stats never piles up.
    if (running) timer = setTimeout(() => void tick(), intervalMs);
  }

  return {
    sample,
    start() {
      if (running) return;
      running = true;
      void tick();
    },
    stop() {
      running = false;
      if (timer !== null) clearTimeout(timer);
      timer = null;
    },
    subscribe(listener) {
      listeners.add(listener);
      if (last) listener(last);
      return () => listeners.delete(listener);
    },
    history(range, step) {
      return store.history(range, now(), step);
    },
  };
}

/** Time spent by all the cores since the boot, in ticks, and how many cores there are. */
async function readCpu(procDir: string) {
  const lines = (await readFile(join(procDir, "stat"), "utf8")).split("\n");
  // cpu user nice system idle iowait irq softirq steal guest guest_nice: guest is counted in user.
  const fields = lines[0]!.trim().split(/\s+/).slice(1, 9).map(Number);
  const total = fields.reduce((sum, value) => sum + value, 0);
  const idle = fields[3]! + fields[4]!;
  const cores = lines.filter((line) => /^cpu\d+\s/.test(line)).length;
  return { busy: total - idle, total, cores: Math.max(cores, 1) };
}

/**
 * How long the server has been running, in seconds: the first field of /proc/uptime. The headline of the
 * overview tells it; null when the kernel does not answer, which never stops a sample.
 */
async function readUptime(procDir: string): Promise<number | null> {
  try {
    const seconds = Number((await readFile(join(procDir, "uptime"), "utf8")).trim().split(/\s+/)[0]);
    return Number.isFinite(seconds) && seconds >= 0 ? seconds : null;
  } catch {
    return null;
  }
}

/** In bytes: /proc/meminfo counts kB, which are KiB. */
async function readMemory(procDir: string) {
  const text = await readFile(join(procDir, "meminfo"), "utf8");
  const field = (name: string) => Number(new RegExp(`^${name}:\\s+(\\d+)`, "m").exec(text)?.[1] ?? 0) * 1024;
  return { total: field("MemTotal"), available: field("MemAvailable") };
}

/** Bytes received and sent since the boot by the real interfaces. */
async function readNetwork(procDir: string) {
  const lines = (await readFile(join(procDir, "net", "dev"), "utf8")).split("\n").slice(2);
  let received = 0;
  let sent = 0;
  for (const line of lines) {
    const separator = line.indexOf(":");
    if (separator < 0) continue;
    const name = line.slice(0, separator).trim();
    if (VIRTUAL_INTERFACES.test(name)) continue;
    const fields = line.slice(separator + 1).trim().split(/\s+/).map(Number);
    received += fields[0] ?? 0;
    sent += fields[8] ?? 0;
  }
  return { received, sent };
}

/** As df counts it: the space used, out of what the user may use (the space kept for root aside). Also read by the page Clean up, before and after a clean. */
export async function readDisk(path: string): Promise<DiskUse> {
  const stats = await statfs(path);
  const used = (stats.blocks - stats.bfree) * stats.bsize;
  return { used, total: used + stats.bavail * stats.bsize };
}

/** What each Proto uses: the sum of its running containers. Docker failing leaves the Protos empty. */
async function readProtos(docker: string, protosDir: string, cores: number): Promise<{ protos: ProtoMetrics[]; error: string | null }> {
  try {
    const containers = new Map<string, string>();
    const ps = await run(docker, [
      "ps",
      "--no-trunc",
      "--filter",
      `label=${FOLDER_LABEL}`,
      "--format",
      `{{.ID}}\t{{.Label "${FOLDER_LABEL}"}}`,
    ]);
    for (const line of ps.split("\n")) {
      const [id, folder] = line.split("\t");
      if (id && folder && dirname(folder) === protosDir) containers.set(id, basename(folder));
    }
    if (containers.size === 0) return { protos: [], error: null };

    const stats = await run(docker, [
      "stats",
      "--no-stream",
      "--no-trunc",
      "--format",
      "{{.ID}}\t{{.CPUPerc}}\t{{.MemUsage}}",
      ...containers.keys(),
    ]);
    const protos = new Map<string, ProtoMetrics>();
    for (const line of stats.split("\n")) {
      const [id, cpu, memory] = line.split("\t");
      const name = id && containers.get(id);
      if (!name) continue;
      const proto = protos.get(name) ?? { name, cpu: 0, memory: 0 };
      // A share of one core: of the whole server once divided by the number of cores.
      proto.cpu += (parseFloat(cpu ?? "") || 0) / 100 / cores;
      proto.memory += parseSize(memory?.split("/")[0] ?? "");
      protos.set(name, proto);
    }
    return { protos: [...protos.values()].sort((a, b) => a.name.localeCompare(b.name)), error: null };
  } catch (error) {
    return { protos: [], error: error instanceof Error ? error.message : String(error) };
  }
}

const UNITS: Record<string, number> = {
  b: 1,
  kib: 1024,
  mib: 1024 ** 2,
  gib: 1024 ** 3,
  tib: 1024 ** 4,
  kb: 1000,
  mb: 1000 ** 2,
  gb: 1000 ** 3,
  tb: 1000 ** 4,
};

/** A size as docker stats writes it: 100MiB, 1.5GiB, 512kB. */
export function parseSize(text: string): number {
  const match = /^\s*([\d.]+)\s*([A-Za-z]*)\s*$/.exec(text);
  if (!match) return 0;
  return Math.round(Number(match[1]) * (UNITS[(match[2] || "b").toLowerCase()] ?? 0));
}

function run(command: string, args: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(command, args, { maxBuffer: 4 * 1024 * 1024 }, (error, stdout, stderr) => {
      if (!error) return resolve(stdout);
      reject(new Error(stderr.trim() || `${command} ${args[0]} failed: ${error.message}`));
    });
  });
}
