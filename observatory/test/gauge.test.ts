import { describe, expect, it } from "vitest";
import { GAUGE_CELLS, readGauge } from "../src/lib/gauge.ts";

describe("readGauge", () => {
  it("fills the cells to the nearest, as the mockup draws the memory of the Protos", () => {
    expect(readGauge(1.5, 4).filled).toBe(4);
    expect(readGauge(4.5, 8).filled).toBe(6);
    expect(readGauge(0.7, 8).filled).toBe(1);
    expect(readGauge(1.84, 2).filled).toBe(9);
    expect(readGauge(8, 8)).toEqual({ ratio: 1, filled: GAUGE_CELLS, tone: "bad" });
  });

  it("always fills one cell for a value above zero, and none for zero", () => {
    expect(readGauge(0.01, 100).filled).toBe(1);
    expect(readGauge(0, 100)).toEqual({ ratio: 0, filled: 0, tone: "normal" });
  });

  it("turns warn from 90 % of the maximum, the threshold of a Proto near its ceiling, and bad at it", () => {
    expect(readGauge(89, 100).tone).toBe("normal");
    expect(readGauge(90, 100).tone).toBe("warn");
    expect(readGauge(99, 100).tone).toBe("warn");
    expect(readGauge(100, 100).tone).toBe("bad");
  });

  it("counts a value beyond its maximum as full, and bad", () => {
    expect(readGauge(130, 100)).toEqual({ ratio: 1, filled: 10, tone: "bad" });
  });

  it("takes other thresholds, as the disk of the server at 85 % and 95 %", () => {
    expect(readGauge(86, 100, { warnAt: 0.85, badAt: 0.95 }).tone).toBe("warn");
    expect(readGauge(96, 100, { warnAt: 0.85, badAt: 0.95 }).tone).toBe("bad");
  });

  it("gives an empty gauge when the maximum is unknown, zero or the value is not a number", () => {
    expect(readGauge(3, 0).filled).toBe(0);
    expect(readGauge(3, Number.NaN).filled).toBe(0);
    expect(readGauge(Number.POSITIVE_INFINITY, 10).filled).toBe(0);
    expect(readGauge(-2, 10).filled).toBe(0);
  });
});
