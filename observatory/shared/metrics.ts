// Shared by the server and the interface: the metrics of the server and of each Proto, sampled once
// a minute (server/metrics.ts), as the API serves them live and as history.

import { DAY_MS, HOUR_MS } from "./time.ts";

/** The server at one time. cpu is a share of all its cores, from 0 to 1; sizes are in bytes. */
export interface ServerMetrics {
  cpu: number;
  memoryUsed: number;
  memoryTotal: number;
  diskUsed: number;
  diskTotal: number;
  /** Bytes per second over the last minute, on the network interfaces of the server. */
  networkReceived: number;
  networkSent: number;
}

/** A Proto at one time: the sum of its running containers. cpu is a share of the whole server. */
export interface ProtoMetrics {
  name: string;
  cpu: number;
  memory: number;
}

/** One sample, as the live stream sends it. */
export interface Sample {
  /** Milliseconds since the epoch. */
  at: number;
  server: ServerMetrics;
  /** The Protos with a running container. */
  protos: ProtoMetrics[];
  /** Why Docker could not tell what the Protos use; null when it did. */
  error: string | null;
  /**
   * How long the server had been running at this time, in seconds, as the kernel counts it (/proc/uptime);
   * null when it could not be read, and for a sample stored before the Observatory knew it.
   */
  uptime: number | null;
}

/** How far back the history goes. 12h is the sky of the overview (spec #195). */
export const HISTORY_RANGES = {
  "1h": HOUR_MS,
  "12h": 12 * HOUR_MS,
  "24h": DAY_MS,
  "7d": 7 * DAY_MS,
} as const;
export type HistoryRange = keyof typeof HISTORY_RANGES;

/**
 * The steps a history may be asked in, instead of the automatic buckets of its range: one point per
 * step, aligned on whole steps of the clock, the last one the step under way. 1h is the sky (twelve
 * bars over 12 hours), 30m its 24-hour matrix (48 columns), 5m a finer chart.
 */
export const HISTORY_STEPS = { "5m": 5 * 60 * 1000, "30m": 30 * 60 * 1000, "1h": 60 * 60 * 1000 } as const;
export type HistoryStep = keyof typeof HISTORY_STEPS;
/** The most points a range asked by steps gives: 7d by 5m would be 2016, too many for a page. */
export const MAX_STEPS = 720;

/** The highest values of the server within the period of a point, one sample each (a minute). */
export interface ServerPeak {
  cpu: number;
  memoryUsed: number;
  diskUsed: number;
  networkReceived: number;
  networkSent: number;
  /** Received and sent together, in one sample: the network as the sky draws it. */
  network: number;
}

/** A point of the history of the server: the averages of its period, and their peaks in max. */
export interface ServerPoint extends ServerMetrics {
  /** The start of its period, in milliseconds since the epoch. */
  at: number;
  max: ServerPeak;
}

/** A point of the history of a Proto: the averages of its period, and their peaks in max. */
export interface ProtoPoint {
  /** The start of its period, in milliseconds since the epoch. */
  at: number;
  cpu: number;
  memory: number;
  max: { cpu: number; memory: number };
}

/**
 * The history of a range, over periods of bucketMs: each point the average of the samples of its
 * period, with their maximum (max), so that a brief peak still shows when the average stays low (the
 * height of a bar of the sky is the average, its colour the maximum). A period without a sample has no
 * point: the interface draws it as an hour without data.
 */
export interface History {
  range: HistoryRange;
  /** The step asked, or null for the automatic buckets of the range (a few hundred points at most). */
  step: HistoryStep | null;
  bucketMs: number;
  /**
   * The start of the first period. With a step, the periods are from, from + bucketMs, … up to the
   * one under way: range / step of them, the last one ending after now.
   */
  from: number;
  server: ServerPoint[];
  /** The points of each Proto, by name. */
  protos: Record<string, ProtoPoint[]>;
}

/** The periods of a history asked by steps, their starts in order: every one, with or without a point. */
export function historySlots(history: Pick<History, "from" | "bucketMs" | "range">): number[] {
  const count = Math.round(HISTORY_RANGES[history.range] / history.bucketMs);
  return Array.from({ length: count }, (_, index) => history.from + index * history.bucketMs);
}

/** The start of the first period of a range asked by steps, at now: the last period is the one under way. */
export function firstSlot(range: HistoryRange, step: HistoryStep, now: number): number {
  const bucket = HISTORY_STEPS[step];
  return now - (now % bucket) - HISTORY_RANGES[range] + bucket;
}

/** A range and a step as a query asks them, or why they cannot be served. */
export type HistoryQuery = { range: HistoryRange; step: HistoryStep | null } | { error: string };

/**
 * Reads the range and the step of a query of the history (GET /api/metrics/history, GET
 * /api/pulses/history): an unknown one, or a step that gives more than MAX_STEPS points, is refused.
 */
export function readHistoryQuery(range: string | undefined, step: string | undefined, fallback: HistoryRange): HistoryQuery {
  const asked = range ?? fallback;
  if (!Object.hasOwn(HISTORY_RANGES, asked)) {
    return { error: `Unknown range ${asked}: ask for ${Object.keys(HISTORY_RANGES).join(", ")}.` };
  }
  if (step === undefined) return { range: asked as HistoryRange, step: null };
  if (!Object.hasOwn(HISTORY_STEPS, step)) {
    return { error: `Unknown step ${step}: ask for ${Object.keys(HISTORY_STEPS).join(", ")}.` };
  }
  const length = HISTORY_RANGES[asked as HistoryRange];
  const bucket = HISTORY_STEPS[step as HistoryStep];
  if (bucket > length || length / bucket > MAX_STEPS) {
    return { error: `A step of ${step} over ${asked} gives too many or too few points: ask for a longer step, or a shorter range.` };
  }
  return { range: asked as HistoryRange, step: step as HistoryStep };
}
