import { describe, expect, it } from "vitest";
import type { History, ServerPoint } from "../shared/metrics.ts";
import type { PulseHistory } from "../shared/pulsars.ts";
import {
  type Bar,
  levelOf,
  litDots,
  missingBars,
  peakBar,
  protoBars,
  pulseBars,
  pulseTotals,
  serverBars,
  serverChange,
  tickIndexes,
  toPeak,
  valueSpan,
} from "../src/lib/sky-bars.ts";

// The bars of the sky and the dots of its matrix (#202), read from a history asked by steps: the
// height from the average, the colour from the maximum (a brief peak colours its bar), the hours
// without data, the network scaled to its peak, the Pulses, and the dots of a column.

const HOUR = 60 * 60 * 1000;
const FROM = Date.parse("2026-10-24T10:00:00Z");
const GB = 1e9;

function point(at: number, fields: Partial<ServerPoint> = {}, max: Partial<ServerPoint["max"]> = {}): ServerPoint {
  const base = {
    at,
    cpu: 0.2,
    memoryUsed: 4 * GB,
    memoryTotal: 16 * GB,
    diskUsed: 50 * GB,
    diskTotal: 100 * GB,
    networkReceived: 1000,
    networkSent: 500,
    ...fields,
  };
  return {
    ...base,
    max: {
      cpu: base.cpu,
      memoryUsed: base.memoryUsed,
      diskUsed: base.diskUsed,
      networkReceived: base.networkReceived,
      networkSent: base.networkSent,
      network: base.networkReceived + base.networkSent,
      ...max,
    },
  };
}

/** A history of 12 hours by the hour, with the points given (the others without data). */
function history(server: ServerPoint[], protos: History["protos"] = {}): History {
  return { range: "12h", step: "1h", bucketMs: HOUR, from: FROM, server, protos };
}

const hour = (index: number) => FROM + index * HOUR;

describe("levels of the sky", () => {
  it("climbs the four levels, then warns from 85 % and fails from 95 %, just below and just above", () => {
    expect(levelOf(0.29)).toBe("sky-1");
    expect(levelOf(0.3)).toBe("sky-2");
    expect(levelOf(0.5)).toBe("sky-3");
    expect(levelOf(0.7)).toBe("sky-4");
    expect(levelOf(0.849)).toBe("sky-4");
    expect(levelOf(0.85)).toBe("warn");
    expect(levelOf(0.949)).toBe("warn");
    expect(levelOf(0.95)).toBe("bad");
  });

  it("never warns nor fails a value scaled to its own peak", () => {
    expect(levelOf(1, true)).toBe("sky-4");
    expect(levelOf(0.96, true)).toBe("sky-4");
  });
});

describe("bars of the server", () => {
  it("gives one bar per hour, an hour without a sample without data", () => {
    const bars = serverBars(history([point(hour(3)), point(hour(11))]), "cpu");
    expect(bars).toHaveLength(12);
    expect(bars.map((bar) => bar.at)).toEqual(Array.from({ length: 12 }, (_, index) => hour(index)));
    expect(bars[0]).toEqual({ at: hour(0), height: null, tone: null, value: null, peak: null });
    expect(bars[3]).toMatchObject({ height: 0.2, tone: "sky-1" });
    expect(missingBars(bars)).toBe(10);
  });

  it("colours a bar by the maximum of its hour: a brief peak shows though the average stays low", () => {
    const [bar] = serverBars(history([point(hour(0), { cpu: 0.12 }, { cpu: 0.97 })]), "cpu");
    expect(bar).toMatchObject({ height: 0.12, tone: "bad", value: 0.12, peak: 0.97 });
    const [near] = serverBars(history([point(hour(0), { cpu: 0.12 }, { cpu: 0.86 })]), "cpu");
    expect(near!.tone).toBe("warn");
  });

  it("reads the memory and the disk as shares of the server", () => {
    const points = [point(hour(0), { memoryUsed: 8 * GB, diskUsed: 90 * GB }, { memoryUsed: 14 * GB, diskUsed: 96 * GB })];
    expect(serverBars(history(points), "memory")[0]).toMatchObject({ height: 0.5, tone: "warn", peak: 14 / 16 });
    expect(serverBars(history(points), "disk")[0]).toMatchObject({ height: 0.9, tone: "bad", peak: 0.96 });
  });

  it("scales the network to its highest peak over the range, never warn nor bad", () => {
    const bars = serverBars(
      history([point(hour(0), { networkReceived: 1000, networkSent: 0 }, { network: 4000 }), point(hour(1), { networkReceived: 500, networkSent: 500 })]),
      "network",
    );
    expect(bars[0]).toMatchObject({ height: 0.25, tone: "sky-4", value: 1000, peak: 4000 });
    expect(bars[1]).toMatchObject({ height: 0.25, tone: "sky-1", value: 1000, peak: 1000 });
  });

  it("tells the peak and its hour, the span of the averages, and how the disk changed", () => {
    const full = history([
      point(hour(2), { cpu: 0.3, diskUsed: 50 * GB }, { cpu: 0.74 }),
      point(hour(5), { cpu: 0.5, diskUsed: 51.1 * GB }, { cpu: 0.6 }),
    ]);
    const bars = serverBars(full, "cpu");
    expect(peakBar(bars)).toMatchObject({ at: hour(2), peak: 0.74 });
    expect(valueSpan(bars)).toEqual({ low: 0.3, high: 0.5 });
    expect(serverChange(full, "diskUsed")).toBeCloseTo(1.1 * GB);
    expect(peakBar(serverBars(history([]), "cpu"))).toBeNull();
    expect(valueSpan([])).toBeNull();
    expect(serverChange(history([point(hour(0))]), "diskUsed")).toBeNull();
  });
});

describe("bars of a Proto", () => {
  const protos = {
    shop: [{ at: hour(1), cpu: 0.1, memory: 1 * GB, max: { cpu: 0.2, memory: 1.9 * GB } }],
  };

  it("reads its CPU as a share of the server, and an hour where it did not run without data", () => {
    const bars = protoBars(history([], protos), "shop", "cpu");
    expect(bars[0]!.height).toBeNull();
    expect(bars[1]).toMatchObject({ height: 0.1, tone: "sky-1", peak: 0.2 });
    expect(missingBars(protoBars(history([], protos), "blog", "cpu"))).toBe(12);
  });

  it("reads its memory against its ceiling, warning near it, or scaled to its own peak without one", () => {
    expect(protoBars(history([], protos), "shop", "memory", 2 * GB)[1]).toMatchObject({ height: 0.5, tone: "bad" });
    expect(protoBars(history([], protos), "shop", "memory")[1]).toMatchObject({ height: 1 / 1.9, tone: "sky-4" });
  });
});

describe("bars of the Pulses", () => {
  const pulses: PulseHistory = {
    range: "12h",
    step: "1h",
    bucketMs: HOUR,
    from: FROM,
    slots: [
      { at: hour(0), succeeded: 2, failed: 0, failing: [] },
      { at: hour(1), succeeded: 1, failed: 1, failing: [{ proto: "atlas", pulsar: "health-check" }] },
      { at: hour(2), succeeded: 0, failed: 0, failing: [] },
      { at: hour(3), succeeded: 3, failed: 1, failing: [{ proto: "atlas", pulsar: "health-check" }] },
    ],
  };

  it("draws the Pulses against the busiest hour, red when one failed, an hour without a Pulse empty", () => {
    expect(pulseBars(pulses).map((bar) => [bar.height, bar.tone])).toEqual([
      [0.5, "sky-3"],
      [0.5, "bad"],
      [0, "empty"],
      [1, "bad"],
    ]);
  });

  it("adds them up, each failing Pulsar once", () => {
    expect(pulseTotals(pulses)).toEqual({ ran: 8, failed: 2, failing: [{ proto: "atlas", pulsar: "health-check" }] });
  });
});

describe("bars against their peak", () => {
  const bar = (height: number | null, tone: Bar["tone"] = "sky-1"): Bar => ({ at: 0, height, tone, value: height, peak: height });

  it("fills the height with the highest bar and keeps the share of each other one, colours unchanged", () => {
    const drawn = toPeak([bar(0.02), bar(0.04, "sky-2"), bar(null, null), bar(0, "empty")]);
    expect(drawn.map((one) => one.height)).toEqual([0.5, 1, null, 0]);
    expect(drawn.map((one) => one.tone)).toEqual(["sky-1", "sky-2", null, "empty"]);
    expect(drawn[0]!.value).toBe(0.02);
  });

  it("leaves bars without any height as they are", () => {
    const bars = [bar(0), bar(null, null)];
    expect(toPeak(bars)).toBe(bars);
  });
});

describe("dots of the matrix", () => {
  it("lights the dots up to the average, at least one when there is something, none without data", () => {
    expect(litDots(null, 12)).toBe(0);
    expect(litDots(0, 12)).toBe(0);
    expect(litDots(0.01, 12)).toBe(1);
    expect(litDots(0.5, 12)).toBe(6);
    expect(litDots(1, 8)).toBe(8);
    expect(litDots(1.4, 8)).toBe(8);
  });

  it("writes a time under the start and each quarter of 48 half hours", () => {
    expect(tickIndexes(48)).toEqual([0, 12, 24, 36]);
  });
});
