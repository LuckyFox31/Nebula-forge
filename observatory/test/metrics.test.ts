import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { openActivityStore } from "../server/activity.ts";
import { createApp } from "../server/app.ts";
import { createSampler, type Sampler } from "../server/metrics.ts";
import { openMetricsStore, type MetricsStore } from "../server/metrics-store.ts";
import { openStore, type Store } from "../server/store.ts";
import type { History, Sample } from "../shared/metrics.ts";

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const MINUTE = 60 * 1000;
const DAY = 24 * 60 * MINUTE;
const MiB = 1024 * 1024;
const GiB = 1024 * MiB;

let directory: string;
let proc: string;
let store: Store;
let metricsStore: MetricsStore;
let sampler: Sampler;
let clock: number;
let app: ReturnType<typeof createApp>;

// /proc of a server with two cores, as the kernel writes it.
function setCpu(user: number, idle: number) {
  writeFileSync(
    join(proc, "stat"),
    `cpu  ${user} 0 0 ${idle} 0 0 0 0 0 0\ncpu0 ${user / 2} 0 0 ${idle / 2} 0 0 0 0 0 0\n` +
      `cpu1 ${user / 2} 0 0 ${idle / 2} 0 0 0 0 0 0\nintr 12345\nctxt 6789\n`,
  );
}

function setMemory(totalKiB: number, availableKiB: number) {
  writeFileSync(
    join(proc, "meminfo"),
    `MemTotal:       ${totalKiB} kB\nMemFree:         1000 kB\nMemAvailable:   ${availableKiB} kB\nBuffers:          100 kB\n`,
  );
}

/** Seconds since the boot, then the idle time of all the cores, as /proc/uptime writes them. */
function setUptime(seconds: number) {
  writeFileSync(join(proc, "uptime"), `${seconds.toFixed(2)} ${(seconds * 1.7).toFixed(2)}\n`);
}

/** Bytes received and sent by each interface. */
function setNetwork(interfaces: Record<string, [number, number]>) {
  const lines = Object.entries(interfaces).map(
    ([name, [received, sent]]) => `${name.padStart(6)}: ${received} 10 0 0 0 0 0 0 ${sent} 10 0 0 0 0 0 0`,
  );
  writeFileSync(
    join(proc, "net", "dev"),
    "Inter-|   Receive                                                |  Transmit\n" +
      " face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed\n" +
      `${lines.join("\n")}\n`,
  );
}

// docker is replaced by a fake one: it logs its arguments, and prints the containers of the Protos
// (docker ps) and their use (docker stats), or fails with a message, like the real one.
function setContainers(ps: string, stats: string) {
  writeFileSync(join(directory, "ps"), ps);
  writeFileSync(join(directory, "stats"), stats);
}

function setDockerFailure(message: string) {
  writeFileSync(join(directory, "docker-fails"), message);
}

function dockerCalls(): string[] {
  return readFileSync(join(directory, "docker.log"), "utf8").split("\n").filter(Boolean);
}

function newSampler() {
  return createSampler({
    store: metricsStore,
    procDir: proc,
    diskPath: directory,
    docker: join(directory, "bin", "docker"),
    protosDir: "/home/dev/protos",
    now: () => clock,
    intervalMs: 20,
  });
}

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-metrics-"));
  proc = join(directory, "proc");
  mkdirSync(join(proc, "net"), { recursive: true });
  mkdirSync(join(directory, "bin"));
  const docker = join(directory, "bin", "docker");
  writeFileSync(
    docker,
    `#!/bin/sh
echo "$*" >> "${directory}/docker.log"
if [ -s "${directory}/docker-fails" ]; then
  cat "${directory}/docker-fails" >&2
  exit 1
fi
case "$1" in
  ps) cat "${directory}/ps" ;;
  stats) cat "${directory}/stats" ;;
esac
`,
  );
  chmodSync(docker, 0o755);
  writeFileSync(join(directory, "docker.log"), "");
  writeFileSync(join(directory, "docker-fails"), "");
  setCpu(1000, 3000);
  setMemory(8 * 1024 * 1024, 6 * 1024 * 1024);
  setUptime(12 * 24 * 3600 + 42.5);
  setNetwork({ lo: [500, 500], eth0: [1_000_000, 200_000] });
  setContainers("", "");
  clock = Date.UTC(2026, 9, 1, 12);
  store = openStore(join(directory, "observatory.db"));
  metricsStore = openMetricsStore(join(directory, "metrics.db"));
  sampler = newSampler();
  app = createApp({
    store,
    activity: openActivityStore(":memory:"),
    passwordDigest: vector.digest,
    now: () => clock,
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: "https://code.example.com",
    metrics: sampler,
    heartbeatMs: 20,
  });
});

afterEach(() => {
  sampler.stop();
  store.close();
  metricsStore.close();
  rmSync(directory, { recursive: true, force: true });
});

function request(path: string, init: { method?: string; cookie?: string; csrf?: string; body?: unknown } = {}) {
  const headers = new Headers({ Host: HOST });
  if (init.cookie) headers.set("Cookie", init.cookie);
  if (init.csrf) headers.set("X-CSRF-Token", init.csrf);
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  return app.request(`https://${HOST}${path}`, {
    method: init.method ?? "GET",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
}

async function signIn() {
  const response = await request("/api/login", { method: "POST", body: { password: vector.password } });
  expect(response.status).toBe(200);
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

async function history(cookie: string, range = "1h") {
  const response = await request(`/api/metrics/history?range=${range}`, { cookie });
  expect(response.status).toBe(200);
  return (await response.json()) as History;
}

/** The first sample only reads the counters: rates need two readings. The next minute samples. */
async function sampleTwice() {
  expect(await sampler.sample()).toBeNull();
  clock += MINUTE;
  return (await sampler.sample())!;
}

/** Reads the events of a stream of server-sent events, one at a time; null once it is closed. */
function events(response: Response) {
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  return {
    async next(): Promise<{ event: string; data: unknown } | null> {
      for (;;) {
        const end = buffer.indexOf("\n\n");
        if (end >= 0) {
          const block = buffer.slice(0, end);
          buffer = buffer.slice(end + 2);
          const fields = block.split("\n").filter((line) => !line.startsWith(":"));
          if (fields.length === 0) continue;
          const event = fields.find((line) => line.startsWith("event: "))?.slice(7) ?? "message";
          const data = fields
            .filter((line) => line.startsWith("data: "))
            .map((line) => line.slice(6))
            .join("\n");
          return { event, data: JSON.parse(data) };
        }
        const timeout = new Promise<never>((_, reject) => setTimeout(() => reject(new Error("no event in 2 s")), 2000));
        const { value, done } = await Promise.race([reader.read(), timeout]);
        if (done) return null;
        buffer += decoder.decode(value, { stream: true });
      }
    },
    close: () => reader.cancel(),
  };
}

describe("sampling of the server", () => {
  it("reads the CPU, memory, disk and network of the server from /proc", async () => {
    expect(await sampler.sample()).toBeNull();
    clock += MINUTE;
    // A quarter of the time of both cores was busy during the minute.
    setCpu(1250, 3750);
    setMemory(8 * 1024 * 1024, 2 * 1024 * 1024);
    setNetwork({ lo: [500, 500], eth0: [7_000_000, 1_400_000] });
    const sample = (await sampler.sample())!;

    expect(sample.at).toBe(clock);
    expect(sample.server.cpu).toBeCloseTo(0.25);
    expect(sample.server.memoryTotal).toBe(8 * GiB);
    expect(sample.server.memoryUsed).toBe(6 * GiB);
    expect(sample.server.networkReceived).toBe(100_000);
    expect(sample.server.networkSent).toBe(20_000);
    expect(sample.server.diskTotal).toBeGreaterThan(0);
    expect(sample.server.diskUsed).toBeGreaterThan(0);
    expect(sample.server.diskUsed).toBeLessThanOrEqual(sample.server.diskTotal);
  });

  it("reads how long the server has been running from /proc/uptime", async () => {
    await sampler.sample();
    clock += MINUTE;
    setUptime(12 * 24 * 3600 + 102.5);
    const sample = (await sampler.sample())!;
    expect(sample.uptime).toBe(12 * 24 * 3600 + 102.5);
  });

  it("still samples without /proc/uptime, the uptime unknown", async () => {
    rmSync(join(proc, "uptime"));
    const sample = await sampleTwice();
    expect(sample.uptime).toBeNull();
    expect(sample.server.memoryTotal).toBe(8 * GiB);
  });

  it("counts neither loopback nor the interfaces of Docker and WireGuard, which repeat the traffic of the others", async () => {
    setNetwork({ lo: [0, 0], eth0: [0, 0], docker0: [0, 0], "br-1a2b3c": [0, 0], veth9f8e: [0, 0], wg0: [0, 0] });
    await sampler.sample();
    clock += MINUTE;
    setNetwork({
      lo: [60_000_000, 60_000_000],
      eth0: [600_000, 60_000],
      docker0: [60_000_000, 60_000_000],
      "br-1a2b3c": [60_000_000, 60_000_000],
      veth9f8e: [60_000_000, 60_000_000],
      wg0: [60_000_000, 60_000_000],
    });
    const sample = (await sampler.sample())!;
    expect(sample.server.networkReceived).toBe(10_000);
    expect(sample.server.networkSent).toBe(1_000);
  });
});

describe("sampling of the Protos", () => {
  it("adds up the containers of each Proto, attached by the folder of their compose project", async () => {
    // c4 belongs to a compose project outside the folder of the Protos: not a Proto.
    setContainers(
      "c1\t/home/dev/protos/shop\nc2\t/home/dev/protos/shop\nc3\t/home/dev/protos/blog\nc4\t/opt/tools\n",
      "c1\t50.00%\t100MiB / 7.6GiB\nc2\t10.00%\t512KiB / 7.6GiB\nc3\t--\t1.5GiB / 7.6GiB\n",
    );
    const sample = await sampleTwice();

    // docker stats gives the CPU of a container as a share of one core: here, of two.
    expect(sample.protos).toEqual([
      { name: "blog", cpu: 0, memory: 1.5 * GiB },
      { name: "shop", cpu: expect.closeTo(0.3) as number, memory: 100 * MiB + 512 * 1024 },
    ]);
    expect(sample.error).toBeNull();
    const calls = dockerCalls();
    expect(calls).toContain(
      "ps --no-trunc --filter label=com.docker.compose.project.working_dir" +
        ' --format {{.ID}}\t{{.Label "com.docker.compose.project.working_dir"}}',
    );
    expect(calls).toContain("stats --no-stream --no-trunc --format {{.ID}}\t{{.CPUPerc}}\t{{.MemUsage}} c1 c2 c3");
  });

  it("does not ask docker stats without a running container", async () => {
    const sample = await sampleTwice();
    expect(sample.protos).toEqual([]);
    expect(dockerCalls().filter((call) => call.startsWith("stats"))).toEqual([]);
  });

  it("still samples the server when Docker fails, and tells why", async () => {
    setDockerFailure("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?");
    const sample = await sampleTwice();
    expect(sample.server.memoryUsed).toBe(2 * GiB);
    expect(sample.protos).toEqual([]);
    expect(sample.error).toBe(
      "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?",
    );
  });
});

describe("history of the metrics", () => {
  it("needs a session", async () => {
    expect((await request("/api/metrics/history")).status).toBe(401);
  });

  it("gives every sample of the last hour, for the server and each Proto", async () => {
    const { cookie } = await signIn();
    setContainers("c1\t/home/dev/protos/shop\n", "c1\t20.00%\t200MiB / 7.6GiB\n");
    await sampleTwice();
    const first = clock;
    clock += MINUTE;
    await sampler.sample();

    const { range, bucketMs, server, protos } = await history(cookie);
    expect(range).toBe("1h");
    expect(bucketMs).toBe(MINUTE);
    expect(server.map((point) => point.at)).toEqual([first, first + MINUTE]);
    expect(server[0]).toMatchObject({ memoryUsed: 2 * GiB, memoryTotal: 8 * GiB });
    expect(protos.shop!.map((point) => point.at)).toEqual([first, first + MINUTE]);
    expect(protos.shop![0]).toEqual({
      at: first,
      cpu: expect.closeTo(0.1) as number,
      memory: 200 * MiB,
      max: { cpu: expect.closeTo(0.1) as number, memory: 200 * MiB },
    });
  });

  it("averages longer ranges over buckets: a few hundred points at most", async () => {
    const { cookie } = await signIn();
    await sampler.sample();
    for (let minute = 0; minute < 8; minute++) {
      clock += MINUTE;
      setMemory(8 * 1024 * 1024, (6 - (minute % 2)) * 1024 * 1024);
      await sampler.sample();
    }
    const day = await history(cookie, "24h");
    expect(day.bucketMs).toBe(4 * MINUTE);
    expect(day.server.length).toBeLessThanOrEqual(3);
    for (const point of day.server) expect(point.at % day.bucketMs).toBe(0);
    const week = await history(cookie, "7d");
    expect(week.bucketMs).toBe(28 * MINUTE);
    expect(Math.ceil((7 * DAY) / week.bucketMs)).toBeLessThanOrEqual(360);
  });

  it("refuses an unknown range", async () => {
    const { cookie } = await signIn();
    expect((await request("/api/metrics/history?range=1y", { cookie })).status).toBe(400);
  });

  describe("by steps, for the sky", () => {
    const HOUR = 60 * MINUTE;
    /** A sample of the server (and of shop, when given) stored as the sampler would. */
    function keep(at: number, cpu: number, memoryGiB: number, shop?: { cpu: number; memoryMiB: number }) {
      metricsStore.record({
        at,
        server: {
          cpu,
          memoryUsed: memoryGiB * GiB,
          memoryTotal: 8 * GiB,
          diskUsed: 40 * GiB,
          diskTotal: 100 * GiB,
          networkReceived: cpu * 1000,
          networkSent: 500,
        },
        protos: shop ? [{ name: "shop", cpu: shop.cpu, memory: shop.memoryMiB * MiB }] : [],
        error: null,
        uptime: null,
      });
    }

    async function stepped(cookie: string, query: string) {
      const response = await request(`/api/metrics/history?${query}`, { cookie });
      expect(response.status).toBe(200);
      return (await response.json()) as History;
    }

    beforeEach(() => {
      // 12:30: the hour under way began at 12:00.
      clock = Date.UTC(2026, 9, 1, 12, 30);
      const noon = Date.UTC(2026, 9, 1, 12);
      keep(noon - 12 * HOUR + 50 * MINUTE, 0.7, 7); // 00:50, before the 12 hours
      keep(noon - HOUR + 10 * MINUTE, 0.1, 2, { cpu: 0.05, memoryMiB: 100 }); // 11:10
      keep(noon - HOUR + 40 * MINUTE, 0.9, 6, { cpu: 0.25, memoryMiB: 300 }); // 11:40, a brief peak
      keep(noon + 5 * MINUTE, 0.2, 3); // 12:05
    });

    it("gives the last 12 hours by the hour, with the average and the maximum, for the server and each Proto", async () => {
      const { cookie } = await signIn();
      const noon = Date.UTC(2026, 9, 1, 12);
      const history = await stepped(cookie, "range=12h&step=1h");
      expect(history).toMatchObject({ range: "12h", step: "1h", bucketMs: HOUR, from: noon - 11 * HOUR });
      expect(history.server.map((point) => point.at)).toEqual([noon - HOUR, noon]);
      expect(history.server[0]).toMatchObject({
        cpu: expect.closeTo(0.5) as number,
        memoryUsed: 4 * GiB,
        memoryTotal: 8 * GiB,
        max: { cpu: 0.9, memoryUsed: 6 * GiB, diskUsed: 40 * GiB, networkReceived: 900, networkSent: 500, network: 1400 },
      });
      expect(history.server[1]).toMatchObject({ cpu: 0.2, max: { cpu: 0.2, memoryUsed: 3 * GiB } });
      expect(history.protos).toEqual({
        shop: [
          {
            at: noon - HOUR,
            cpu: expect.closeTo(0.15) as number,
            memory: 200 * MiB,
            max: { cpu: 0.25, memory: 300 * MiB },
          },
        ],
      });
    });

    it("gives the last 24 hours by half hour, each with its own maximum", async () => {
      const { cookie } = await signIn();
      const noon = Date.UTC(2026, 9, 1, 12);
      const history = await stepped(cookie, "range=24h&step=30m");
      expect(history).toMatchObject({ range: "24h", step: "30m", bucketMs: 30 * MINUTE, from: noon + 30 * MINUTE - 24 * HOUR + 30 * MINUTE });
      expect(history.server.map((point) => [point.at, point.cpu, point.max.cpu])).toEqual([
        [noon - 12 * HOUR + 30 * MINUTE, 0.7, 0.7],
        [noon - HOUR, 0.1, 0.1],
        [noon - HOUR + 30 * MINUTE, 0.9, 0.9],
        [noon, 0.2, 0.2],
      ]);
      expect(history.protos.shop!.map((point) => point.max.memory)).toEqual([100 * MiB, 300 * MiB]);
    });

    it("keeps the automatic buckets without a step", async () => {
      const { cookie } = await signIn();
      const history = await stepped(cookie, "range=12h");
      expect(history.step).toBeNull();
      expect(history.bucketMs).toBe(2 * MINUTE);
      expect(history.server.every((point) => point.max.cpu >= point.cpu)).toBe(true);
    });

    it("refuses an unknown step, and a step that gives too many points", async () => {
      const { cookie } = await signIn();
      expect((await request("/api/metrics/history?range=12h&step=2h", { cookie })).status).toBe(400);
      expect((await request("/api/metrics/history?range=7d&step=5m", { cookie })).status).toBe(400);
    });
  });

  it("purges the samples older than 7 days", async () => {
    setContainers("c1\t/home/dev/protos/shop\n", "c1\t20.00%\t200MiB / 7.6GiB\n");
    await sampleTwice();
    const old = clock;
    clock += 7 * DAY;
    await sampler.sample();
    clock += MINUTE;
    await sampler.sample();

    const db = new DatabaseSync(join(directory, "metrics.db"), { readOnly: true });
    const times = (table: string) =>
      (db.prepare(`SELECT at FROM ${table} ORDER BY at`).all() as { at: number }[]).map((row) => row.at);
    expect(times("server_samples")).toEqual([old + 7 * DAY, old + 7 * DAY + MINUTE]);
    expect(times("proto_samples")).toEqual([old + 7 * DAY, old + 7 * DAY + MINUTE]);
    db.close();
  });

  it("opens a database of before the uptime: its last sample has none, the next ones do", async () => {
    const path = join(directory, "before.db");
    const db = new DatabaseSync(path);
    db.exec(`
      CREATE TABLE server_samples (at INTEGER PRIMARY KEY, cpu REAL NOT NULL, memory_used INTEGER NOT NULL,
        memory_total INTEGER NOT NULL, disk_used INTEGER NOT NULL, disk_total INTEGER NOT NULL,
        network_received REAL NOT NULL, network_sent REAL NOT NULL);
      INSERT INTO server_samples VALUES (${clock}, 0.5, 1, 2, 3, 4, 5, 6);
    `);
    db.close();
    const before = openMetricsStore(path);
    expect(before.latest()).toMatchObject({ at: clock, uptime: null });
    const server = { cpu: 0.1, memoryUsed: 1, memoryTotal: 2, diskUsed: 3, diskTotal: 4, networkReceived: 5, networkSent: 6 };
    before.record({ at: clock + MINUTE, server, protos: [], error: null, uptime: 3600 });
    expect(before.latest()).toMatchObject({ at: clock + MINUTE, uptime: 3600 });
    before.close();
  });
});

describe("live metrics", () => {
  it("needs a session", async () => {
    expect((await request("/api/metrics/events")).status).toBe(401);
  });

  it("sends the last sample at once, then each new one", async () => {
    const { cookie } = await signIn();
    setContainers("c1\t/home/dev/protos/shop\n", "c1\t20.00%\t200MiB / 7.6GiB\n");
    await sampleTwice();
    const response = await request("/api/metrics/events", { cookie });
    expect(response.status).toBe(200);
    expect(response.headers.get("Content-Type")).toContain("text/event-stream");
    const stream = events(response);

    const first = (await stream.next()) as { event: string; data: Sample };
    expect(first.event).toBe("sample");
    expect(first.data).toMatchObject({ at: clock, protos: [{ name: "shop", memory: 200 * MiB }], error: null, uptime: 12 * 24 * 3600 + 42.5 });

    clock += MINUTE;
    setMemory(8 * 1024 * 1024, 4 * 1024 * 1024);
    await sampler.sample();
    const second = (await stream.next()) as { event: string; data: Sample };
    expect(second.data).toMatchObject({ at: clock, server: { memoryUsed: 4 * GiB } });
    await stream.close();
  });

  it("samples once a minute by itself once started", async () => {
    const { cookie } = await signIn();
    sampler.start();
    const stream = events(await request("/api/metrics/events", { cookie }));
    clock += MINUTE;
    expect(await stream.next()).toMatchObject({ event: "sample" });
    await stream.close();
  });

  it("sends the last sample of the history after a restart", async () => {
    const { cookie } = await signIn();
    setContainers("c1\t/home/dev/protos/shop\n", "c1\t20.00%\t200MiB / 7.6GiB\n");
    await sampleTwice();
    sampler = newSampler();
    app = createApp({
      store,
      activity: openActivityStore(":memory:"),
      passwordDigest: vector.digest,
      now: () => clock,
      remoteAddress: () => "172.18.0.2",
      codeServerUrl: "https://code.example.com",
      metrics: sampler,
      heartbeatMs: 20,
    });
    const stream = events(await request("/api/metrics/events", { cookie }));
    expect(await stream.next()).toMatchObject({
      event: "sample",
      data: { at: clock, server: { memoryUsed: 2 * GiB }, protos: [{ name: "shop", memory: 200 * MiB }], uptime: 12 * 24 * 3600 + 42.5 },
    });
    await stream.close();
  });

  it("closes once its session ends", async () => {
    const phone = await signIn();
    const mac = await signIn();
    const stream = events(await request("/api/metrics/events", { cookie: phone.cookie }));
    await request("/api/logout-all", { method: "POST", cookie: mac.cookie, csrf: mac.csrf });
    expect(await stream.next()).toBeNull();
  });
});
