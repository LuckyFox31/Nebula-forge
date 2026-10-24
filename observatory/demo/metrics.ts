import type { Metrics } from "../server/metrics.ts";
import { openMetricsStore } from "../server/metrics-store.ts";
import type { DiskUse } from "../shared/docker.ts";
import type { ProtoMetrics, Sample, ServerMetrics } from "../shared/metrics.ts";

// The metrics of the demo mode: values that move, a sample every few seconds, and a history of 7
// days filled at the start, kept in the real store of the metrics, so that the history is averaged
// as on the server.

const MINUTE = 60 * 1000;
const DAY = 24 * 60 * MINUTE;
const GB = 1_000_000_000;

/**
 * What each running Proto of the demo uses, on average: the memory near what the demo CLI tells of each (demo/data.ts), so
 * that the peak of 12 hours of the list of the Protos stays above what it uses now.
 */
const GIB = 2 ** 30;
const PROTO_LOAD: Record<string, { cpu: number; memory: number }> = {
  "first-light": { cpu: 0.004, memory: 0.38 * GIB },
  shop: { cpu: 0.09, memory: 3 * GIB },
  atlas: { cpu: 0.15, memory: 1.15 * GIB },
  blog: { cpu: 0.01, memory: 0.3 * GIB },
  notes: { cpu: 0.03, memory: 1.75 * GIB },
  sketch: { cpu: 0.02, memory: 0.28 * GIB },
};

/** A wave of a period, from -1 to 1, and a little noise: smooth, and never twice the same. */
function wave(at: number, period: number, phase = 0) {
  return Math.sin((2 * Math.PI * at) / period + phase);
}

/** How often the CPU of the demo peaks for a few minutes (a build, say): its hour turns red in the sky while its average stays low. */
const PEAK_EVERY = 6 * 60 * MINUTE;
const PEAK_LENGTH = 5 * MINUTE;
/** When the demo started: its history before, its live samples after. */
const STARTED = Date.now();

function server(at: number, jitter: number): ServerMetrics {
  // Only in the past filled at the start: a live peak would turn the headline to Storm warning.
  const peaking = at < STARTED && at % PEAK_EVERY < PEAK_LENGTH;
  const busy = peaking ? 0.97 : 0.16 + 0.09 * wave(at, DAY) + 0.05 * wave(at, 37 * MINUTE, 1) + jitter * 0.04;
  return {
    cpu: Math.min(0.97, Math.max(0.02, busy)),
    memoryUsed: Math.round((6.4 + 0.9 * wave(at, DAY, 0.6) + 0.3 * wave(at, 53 * MINUTE) + jitter * 0.1) * GB),
    memoryTotal: 16 * GB,
    // Grows slowly over the week, as images pile up.
    diskUsed: Math.round((61 + 4 * ((at % (7 * DAY)) / (7 * DAY)) + jitter * 0.02) * GB),
    diskTotal: 160 * GB,
    networkReceived: Math.max(0, 180_000 + 120_000 * wave(at, DAY, 2) + jitter * 60_000),
    networkSent: Math.max(0, 90_000 + 60_000 * wave(at, DAY, 2.4) + jitter * 30_000),
  };
}

function protos(at: number, running: string[], jitter: number): ProtoMetrics[] {
  return running
    .filter((name) => name in PROTO_LOAD)
    .map((name, index) => {
      const load = PROTO_LOAD[name]!;
      return {
        name,
        cpu: Math.max(0, load.cpu * (1 + 0.5 * wave(at, (23 + index * 7) * MINUTE, index) + jitter * 0.3)),
        memory: Math.round(load.memory * (1 + 0.08 * wave(at, (41 + index * 5) * MINUTE, index) + jitter * 0.02)),
      };
    });
}

/**
 * The hours without a sample of the demo: from 9 hours before it started, two hours long, so that at least one whole hour of
 * the sky is empty whatever the minute it starts at (a shorter gap may straddle two hours and leave both with a sample).
 */
const GAP_FROM = 9 * 60 * MINUTE;
const GAP_LENGTH = 120 * MINUTE;

/** When the server of the demo booted: 12 days before the demo started, as in the mockup. */
const BOOTED = Date.now() - 12 * DAY - 5 * 60 * MINUTE;

/** A sample, the disk less what the cleans of the demo freed (freed). */
function sample(at: number, running: string[], freed = 0): Sample {
  const jitter = Math.random() * 2 - 1;
  const metrics = server(at, jitter);
  return {
    at,
    server: { ...metrics, diskUsed: Math.max(0, metrics.diskUsed - freed) },
    protos: protos(at, running, jitter),
    error: null,
    uptime: Math.max(0, (at - BOOTED) / 1000),
  };
}

/**
 * The metrics of the demo: the Protos that run are read from the state of the demo at each sample,
 * so that a Proto started from the Observatory shows in the charts, and the bytes its cleans freed
 * (freed) are taken off its disk, which disk() reads at once for the page Clean up.
 */
export function createDemoMetrics(running: () => string[], freed: () => number = () => 0, intervalMs = 5000): Metrics & { stop(): void; disk(): DiskUse } {
  const store = openMetricsStore(":memory:");
  const now = Date.now();
  const already = running();
  for (let at = now - 7 * DAY; at < now; at += 5 * MINUTE) {
    // The Observatory of the demo was stopped for an hour, 9 hours ago: an hour without data, hatched in the sky.
    if (at >= now - GAP_FROM && at < now - GAP_FROM + GAP_LENGTH) continue;
    store.record(sample(at, already));
  }
  const listeners = new Set<(sample: Sample) => void>();
  let last = sample(now, already);
  store.record(last);
  const timer = setInterval(() => {
    last = sample(Date.now(), running(), freed());
    store.record(last);
    for (const listener of listeners) listener(last);
  }, intervalMs);

  return {
    subscribe(listener) {
      listeners.add(listener);
      listener(last);
      return () => listeners.delete(listener);
    },
    history: (range, step) => store.history(range, Date.now(), step),
    disk() {
      const { diskUsed, diskTotal } = server(Date.now(), 0);
      return { used: Math.max(0, diskUsed - freed()), total: diskTotal };
    },
    stop() {
      clearInterval(timer);
      store.close();
    },
  };
}
