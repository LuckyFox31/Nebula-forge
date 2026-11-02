import { historySlots, type History, type ProtoPoint, type ServerPoint } from "../../shared/metrics.ts";
import type { PulseHistory } from "../../shared/pulsars.ts";
import { HEAVY_AT, STORM_AT } from "./sky.ts";

// The bars of the sky and the dots of its matrix (spec #195), read from the history of the metrics
// asked by steps (GET /api/metrics/history?range=12h&step=1h, or 24h and 30m) and from the Pulses
// counted by period (GET /api/pulses/history). Pure, without Vue, tested in test/sky-bars.test.ts:
// the components (components/equinox/SkyBars.vue, DotMatrix.vue) only draw what it reads.
//
// One bar per period: its height is the average of the period, its colour the maximum, so that a brief
// peak colours its bar even when the average stays low. A period without a sample is a bar without
// data (hatched). The colours climb the four levels of the sky, then warn from HEAVY_AT and bad from
// STORM_AT, the thresholds of the headline (lib/sky.ts). The network has no ceiling: it is scaled to
// its own peak over the range, and never turns warn or bad.
//
// Reused by the list of the Protos (CPU and memory over 12 hours) and the page of a Proto (24 hours,
// with the peak and its time): protoBars, peakBar.

/** The colours of a bar: the four levels of the sky (low to high), near the limit, failed, or empty (nothing to draw). */
export const BAR_TONES = ["sky-1", "sky-2", "sky-3", "sky-4", "warn", "bad", "empty"] as const;
export type BarTone = (typeof BAR_TONES)[number];

/** Where each level of the sky starts, as a share of its ceiling: below the first, sky-1. */
export const SKY_LEVELS = { "sky-2": 0.3, "sky-3": 0.5, "sky-4": 0.7 } as const;

/** The metrics of the sky, in the order of its band. */
export const SKY_METRICS = ["cpu", "memory", "disk", "network", "pulses"] as const;
export type SkyMetric = (typeof SKY_METRICS)[number];
/** Those read from the history of the server. */
export type ServerSkyMetric = Exclude<SkyMetric, "pulses">;

/** One period of the sky or of its matrix. */
export interface Bar {
  /** The start of the period, in milliseconds since the epoch. */
  at: number;
  /** From 0 to 1, the average against its scale; null for a period without data. */
  height: number | null;
  /** Its colour, from its maximum; null for a period without data. */
  tone: BarTone | null;
  /**
   * The average of the period in its unit: a share for the CPU, the memory and the disk (memory of a
   * Proto in bytes), bytes per second for the network, the Pulses counted for the Pulses; null without data.
   */
  value: number | null;
  /** The maximum of the period in the same unit (the failed Pulses, for the Pulses); null without data. */
  peak: number | null;
}

/**
 * The colour of a share of a ceiling: the levels of the sky, then warn from HEAVY_AT (85 %) and bad
 * from STORM_AT (95 %). capped: a value scaled to its own peak (the network), never warn nor bad.
 */
export function levelOf(share: number, capped = false): BarTone {
  if (!capped && share >= STORM_AT) return "bad";
  if (!capped && share >= HEAVY_AT) return "warn";
  if (share >= SKY_LEVELS["sky-4"]) return "sky-4";
  if (share >= SKY_LEVELS["sky-3"]) return "sky-3";
  if (share >= SKY_LEVELS["sky-2"]) return "sky-2";
  return "sky-1";
}

const clamp = (share: number) => Math.min(1, Math.max(0, share));

/** The bar of a period without a sample. */
function noData(at: number): Bar {
  return { at, height: null, tone: null, value: null, peak: null };
}

/** Every period of a history asked by steps, with its point or undefined. */
function bySlot<T extends { at: number }>(history: History, points: T[]): { at: number; point: T | undefined }[] {
  const found = new Map(points.map((point) => [point.at, point]));
  return historySlots(history).map((at) => ({ at, point: found.get(at) }));
}

/** A share of a total, 0 when the total is unknown. */
const shareOf = (used: number, total: number) => (total > 0 ? used / total : 0);

/**
 * The bars of a metric of the server, one per period of a history asked by steps. CPU, memory and
 * disk are shares of the server (their peaks too); the network is received and sent together, scaled
 * to its highest peak over the range.
 */
export function serverBars(history: History, metric: ServerSkyMetric): Bar[] {
  const slots = bySlot<ServerPoint>(history, history.server);
  if (metric === "network") {
    const scale = Math.max(0, ...history.server.map((point) => point.max.network));
    return slots.map(({ at, point }) => {
      if (!point) return noData(at);
      const value = point.networkReceived + point.networkSent;
      return {
        at,
        height: scale > 0 ? clamp(value / scale) : 0,
        tone: levelOf(scale > 0 ? point.max.network / scale : 0, true),
        value,
        peak: point.max.network,
      };
    });
  }
  const read = (point: ServerPoint): [number, number] =>
    metric === "cpu"
      ? [point.cpu, point.max.cpu]
      : metric === "memory"
        ? [shareOf(point.memoryUsed, point.memoryTotal), shareOf(point.max.memoryUsed, point.memoryTotal)]
        : [shareOf(point.diskUsed, point.diskTotal), shareOf(point.max.diskUsed, point.diskTotal)];
  return slots.map(({ at, point }) => {
    if (!point) return noData(at);
    const [value, peak] = read(point);
    return { at, height: clamp(value), tone: levelOf(peak), value, peak };
  });
}

/**
 * The bars of the CPU or the memory of a Proto, one per period of a history asked by steps (none for a
 * period where none of its containers ran). The CPU is a share of the server. The memory is in bytes:
 * against its ceiling (limit, in bytes: the colour then warns near it, as the Inbox does at 90 %), or,
 * without one, scaled to its own peak over the range, never warn nor bad.
 */
export function protoBars(history: History, proto: string, metric: "cpu" | "memory", limit?: number | null): Bar[] {
  const points = history.protos[proto] ?? [];
  const slots = bySlot<ProtoPoint>(history, points);
  if (metric === "cpu") {
    return slots.map(({ at, point }) =>
      point ? { at, height: clamp(point.cpu), tone: levelOf(point.max.cpu), value: point.cpu, peak: point.max.cpu } : noData(at),
    );
  }
  const capped = !limit || limit <= 0;
  const scale = capped ? Math.max(0, ...points.map((point) => point.max.memory)) : limit;
  return slots.map(({ at, point }) => {
    if (!point) return noData(at);
    return {
      at,
      height: scale > 0 ? clamp(point.memory / scale) : 0,
      tone: levelOf(scale > 0 ? point.max.memory / scale : 0, capped),
      value: point.memory,
      peak: point.max.memory,
    };
  });
}

/**
 * The bars of the Pulses of every Proto, one per period: the height is the Pulses that ran against the
 * busiest period of the range, the colour bad when one of them failed, else the third level of the sky;
 * a period without a Pulse is empty (a Pulse may well not be due), never without data.
 */
export function pulseBars(pulses: PulseHistory): Bar[] {
  const scale = Math.max(1, ...pulses.slots.map((slot) => slot.succeeded + slot.failed));
  return pulses.slots.map((slot) => {
    const count = slot.succeeded + slot.failed;
    return {
      at: slot.at,
      height: count / scale,
      tone: slot.failed > 0 ? "bad" : count > 0 ? "sky-3" : "empty",
      value: count,
      peak: slot.failed,
    };
  });
}

/** The bars of a range when it could not be read: every period without data. */
export function emptyBars(from: number, bucketMs: number, count: number): Bar[] {
  return Array.from({ length: count }, (_, index) => noData(from + index * bucketMs));
}

/**
 * The bars drawn against the highest of them: the highest fills the height and each other one keeps its
 * share of it, so that the hours compare at a glance even when every value is low (a CPU at 3 %). The
 * colours, from the values against their ceiling, do not change; nor do the bars without data or empty.
 */
export function toPeak(bars: Bar[]): Bar[] {
  const highest = Math.max(0, ...bars.map((bar) => (bar.tone === "empty" ? 0 : (bar.height ?? 0))));
  if (highest <= 0) return bars;
  return bars.map((bar) => (bar.height === null || bar.tone === "empty" ? bar : { ...bar, height: bar.height / highest }));
}

/**
 * How many dots of a column of the matrix are lit, from the bottom, for a height: rounded to the
 * nearest dot, at least one when there is something, none without data.
 */
export function litDots(height: number | null, rows: number): number {
  if (height === null || height <= 0) return 0;
  return Math.min(rows, Math.max(1, Math.round(height * rows)));
}

/** The bar of the highest peak, the first one on a tie; null when no bar has data. */
export function peakBar(bars: Bar[]): Bar | null {
  let best: Bar | null = null;
  for (const bar of bars) if (bar.peak !== null && (best === null || bar.peak > best.peak!)) best = bar;
  return best;
}

/** The lowest and highest averages of the bars with data; null when none has. */
export function valueSpan(bars: Bar[]): { low: number; high: number } | null {
  const values = bars.flatMap((bar) => (bar.value === null ? [] : [bar.value]));
  return values.length ? { low: Math.min(...values), high: Math.max(...values) } : null;
}

/** How many periods have no data. */
export function missingBars(bars: Bar[]): number {
  return bars.filter((bar) => bar.height === null).length;
}

/**
 * How much a value of the server changed over a history: the last point less the first (bytes for
 * the disk), null with fewer than two points.
 */
export function serverChange(history: History, field: "diskUsed" | "memoryUsed"): number | null {
  const points = history.server;
  return points.length >= 2 ? points[points.length - 1]![field] - points[0]![field] : null;
}

/** The Pulses of a range: those that ran, those that failed, and the Pulsars that failed, each once. */
export function pulseTotals(pulses: PulseHistory): { ran: number; failed: number; failing: { proto: string; pulsar: string }[] } {
  const failing: { proto: string; pulsar: string }[] = [];
  let ran = 0;
  let failed = 0;
  for (const slot of pulses.slots) {
    ran += slot.succeeded + slot.failed;
    failed += slot.failed;
    for (const one of slot.failing) {
      if (!failing.some((known) => known.proto === one.proto && known.pulsar === one.pulsar)) failing.push(one);
    }
  }
  return { ran, failed, failing };
}

/** The columns of the matrix that carry a time under it: the start, each quarter, then now (the last). */
export function tickIndexes(count: number): number[] {
  return [0, Math.round(count / 4), Math.round(count / 2), Math.round((3 * count) / 4)];
}
