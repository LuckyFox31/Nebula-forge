import { describe, expect, it } from "vitest";
import { daysAgo, diskCells, FREED_CELLS, splitCells } from "../src/lib/clean.ts";

describe("splitCells", () => {
  it("shares the hundred cells of the bar in proportion, as the mockup draws them", () => {
    expect(splitCells([3_412_000_000, 1_870_000_000, 48_200_000], FREED_CELLS)).toEqual([64, 35, 1]);
  });

  it("always adds up to the cells, to the largest remainder", () => {
    const counts = splitCells([1, 1, 1], FREED_CELLS);
    expect(counts.reduce((sum, count) => sum + count, 0)).toBe(FREED_CELLS);
    expect(counts).toEqual([34, 33, 33]);
  });

  it("gives a cell to a part above zero, however small, taken from the largest", () => {
    expect(splitCells([10_000_000_000, 12_500, 0], FREED_CELLS)).toEqual([99, 1, 0]);
  });

  it("gives no cell when there is nothing to free", () => {
    expect(splitCells([0, 0, 0], FREED_CELLS)).toEqual([0, 0, 0]);
  });
});

describe("diskCells", () => {
  it("draws the disk used, and of it what a clean frees", () => {
    expect(diskCells(112_000_000_000, 240_000_000_000, 5_330_000_000)).toEqual({ used: 28, freeable: 1 });
    expect(diskCells(106_700_000_000, 240_000_000_000, 0)).toEqual({ used: 27, freeable: 0 });
  });

  it("never frees more than is used, nor uses more than the disk", () => {
    expect(diskCells(1_000_000_000, 240_000_000_000, 9_000_000_000)).toEqual({ used: 1, freeable: 1 });
    expect(diskCells(300, 240, 0)).toEqual({ used: 60, freeable: 0 });
  });

  it("draws nothing for a disk it cannot read", () => {
    expect(diskCells(0, 0, 0)).toEqual({ used: 0, freeable: 0 });
  });
});

describe("daysAgo", () => {
  it("counts the days of the calendar, not the hours", () => {
    const now = new Date(2026, 9, 23, 0, 30).getTime();
    expect(daysAgo(new Date(2026, 9, 23, 0, 5).getTime(), now)).toBe(0);
    expect(daysAgo(new Date(2026, 9, 22, 23, 50).getTime(), now)).toBe(1);
    expect(daysAgo(new Date(2026, 9, 12, 9, 2).getTime(), now)).toBe(11);
  });
});
