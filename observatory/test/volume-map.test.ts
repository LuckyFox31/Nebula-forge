import { describe, expect, it } from "vitest";
import type { Volume } from "../shared/docker.ts";
import { BAR_CELLS, MAP_CELLS, barCells, groupOf, volumeMap } from "../src/lib/volume-map.ts";

// The map of the space of the volumes: its shares, its rounding, its groups and its colours.

const GB = 1_000_000_000;

function volume(name: string, proto: string | null, size: number | null, status: Volume["status"] = "used"): Volume {
  return { name, proto, size, status, containers: [] };
}

/** The volumes of the mockup, as the demo gives them. */
const MOCKUP: Volume[] = [
  volume("shop_db", "shop", 1_480_000_000),
  volume("shop_uploads", "shop", 326_000_000),
  volume("atlas_pgdata", "atlas", 4_920_000_000),
  volume("atlas_tiles", "atlas", 12_700_000_000),
  volume("blog_db", "blog", 88_000_000),
  volume("old-api_data", "old-api", 2_150_000_000, "orphan"),
  volume("4f9c1e0b7a2d", null, null, "orphan"),
];

describe("volumeMap", () => {
  it("draws the mockup: one square per share of the space, by Proto, the orphans together", () => {
    const map = volumeMap(MOCKUP);
    expect(map.groups.map((group) => [group.key, group.cells, group.tone])).toEqual([
      ["atlas", 81, "sky-4"],
      [":orphans", 10, "bad"],
      ["shop", 8, "sky-3"],
      ["blog", 1, "sky-2"],
    ]);
    expect(map.cells).toHaveLength(MAP_CELLS);
    expect(map.cells.slice(0, 81).every((cell) => cell === "atlas")).toBe(true);
    expect(map.total).toBe(21_664_000_000);
    expect(map.cellBytes).toBeCloseTo(216_640_000);
  });

  it("counts a volume of unknown size in its group without a square", () => {
    const orphans = volumeMap(MOCKUP).groups.find((group) => group.kind === "orphans")!;
    expect(orphans).toMatchObject({ bytes: 2_150_000_000, volumes: 2, unknown: 1 });
  });

  it("keeps every square empty when no size is known", () => {
    const map = volumeMap([volume("a", "atlas", null), volume("b", null, null, "orphan")]);
    expect(map.total).toBe(0);
    expect(map.cellBytes).toBe(0);
    expect(map.cells).toEqual(Array(MAP_CELLS).fill(null));
    expect(map.groups.map((group) => [group.key, group.cells, group.unknown])).toEqual([
      [":orphans", 0, 1],
      ["atlas", 0, 1],
    ]);
  });

  it("gives nothing for no volume", () => {
    expect(volumeMap([])).toEqual({ total: 0, cellBytes: 0, groups: [], cells: Array(MAP_CELLS).fill(null) });
  });

  it("always adds up to the squares, and gives a tiny Proto one square", () => {
    const map = volumeMap([volume("big", "big", 1000 * GB), volume("tiny", "tiny", 1)]);
    expect(map.groups.map((group) => group.cells)).toEqual([99, 1]);
    const thirds = volumeMap([volume("a", "a", GB), volume("b", "b", GB), volume("c", "c", GB)]);
    expect(thirds.groups.reduce((sum, group) => sum + group.cells, 0)).toBe(MAP_CELLS);
  });

  it("names the three largest Protos and gathers the others in one colour", () => {
    const map = volumeMap([
      volume("a", "a", 5 * GB),
      volume("b", "b", 4 * GB),
      volume("c", "c", 3 * GB),
      volume("d", "d", 2 * GB),
      volume("e", "e", 0.5 * GB),
      volume("f", null, null),
    ]);
    expect(map.groups.map((group) => [group.key, group.tone, group.volumes])).toEqual([
      ["a", "sky-4", 1],
      ["b", "sky-3", 1],
      ["c", "sky-2", 1],
      [":others", "sky-1", 3],
    ]);
    expect(groupOf(map, volume("e", "e", GB))?.key).toBe(":others");
    expect(groupOf(map, volume("f", null, null))?.key).toBe(":others");
    expect(groupOf(map, volume("a", "a", GB))?.tone).toBe("sky-4");
  });

  it("puts the volumes of no Proto that a container has in their own group", () => {
    const map = volumeMap([volume("a", "atlas", 3 * GB), volume("loose", null, GB)]);
    expect(map.groups.map((group) => [group.key, group.kind, group.tone])).toEqual([
      ["atlas", "proto", "sky-4"],
      [":none", "none", "sky-3"],
    ]);
  });

  it("draws an orphan in the orphans, whatever Proto it was left by", () => {
    const map = volumeMap(MOCKUP);
    expect(groupOf(map, MOCKUP[5]!)?.kind).toBe("orphans");
  });
});

describe("barCells", () => {
  it("fills the bar by the share of the largest volume, at least one square", () => {
    expect(barCells(12.7 * GB, 12.7 * GB)).toBe(BAR_CELLS);
    expect(barCells(4.92 * GB, 12.7 * GB)).toBe(8);
    expect(barCells(88_000_000, 12.7 * GB)).toBe(1);
  });

  it("leaves the bar empty for an unknown or empty size", () => {
    expect(barCells(null, GB)).toBe(0);
    expect(barCells(0, GB)).toBe(0);
    expect(barCells(GB, 0)).toBe(0);
  });
});
