import type { Volume } from "../../shared/docker.ts";

// The map of the space of the volumes (Equinox, page Volumes): a grid of squares, each one about the
// same share of the space, coloured by who holds it. The volumes are gathered by Proto, the orphans
// together whatever Proto they were left by, the three largest Protos named and the others gathered.
// A volume whose size Docker cannot tell holds no square: its group says how many it has.
//
// Pure and free of Vue, so that the shares, the rounding and the colours are tested on their own
// (test/volume-map.test.ts); the page only draws what it returns.

/** The squares of the map: 50 across on a computer, 25 on a phone. */
export const MAP_CELLS = 100;

/** The squares of the bar beside the size of each volume, the largest volume filling it. */
export const BAR_CELLS = 20;

/** The Protos named on the map, the largest first; the others share one group. */
export const NAMED_PROTOS = 3;

/** The colour of a group: a level of the sky for the Protos, from the largest (4) down, bad for the orphans. */
export type MapTone = "sky-4" | "sky-3" | "sky-2" | "sky-1" | "bad";

/** Who holds a group of volumes. */
export type MapGroupKind = "proto" | "others" | "orphans" | "none";

/** A group of volumes on the map, one entry of its legend. */
export interface MapGroup {
  /** The name of the Proto for kind proto; ":others", ":orphans" or ":none" otherwise. */
  key: string;
  kind: MapGroupKind;
  /** The bytes of its volumes whose size is known. */
  bytes: number;
  /** Its volumes, sizes known or not. */
  volumes: number;
  /** Its volumes whose size Docker cannot tell. */
  unknown: number;
  /** The squares it fills on the map. */
  cells: number;
  tone: MapTone;
}

/** The map of the space: its groups, largest first, and its squares. */
export interface VolumeMap {
  /** The bytes of every volume whose size is known. */
  total: number;
  /** About what one square stands for; 0 when no size is known. */
  cellBytes: number;
  groups: MapGroup[];
  /** The key of the group of each square, in order; null for an empty square (no size known at all). */
  cells: (string | null)[];
}

const SKY: MapTone[] = ["sky-4", "sky-3", "sky-2", "sky-1"];

/** The key of the group that holds a volume, before the smaller Protos are gathered. */
function ownerOf(volume: Volume): string {
  if (volume.status === "orphan") return ":orphans";
  return volume.proto ?? ":none";
}

/** The map of the space the volumes take, on a number of squares. */
export function volumeMap(volumes: readonly Volume[], cells = MAP_CELLS): VolumeMap {
  const owners = new Map<string, { bytes: number; volumes: number; unknown: number }>();
  for (const volume of volumes) {
    const key = ownerOf(volume);
    const owner = owners.get(key) ?? { bytes: 0, volumes: 0, unknown: 0 };
    owner.volumes++;
    if (volume.size === null) owner.unknown++;
    else owner.bytes += volume.size;
    owners.set(key, owner);
  }
  const bySize = (a: { bytes: number; key: string }, b: { bytes: number; key: string }) => b.bytes - a.bytes || a.key.localeCompare(b.key);
  const protos = [...owners].filter(([key]) => !key.startsWith(":")).map(([key, owner]) => ({ key, ...owner })).sort(bySize);
  const groups: Omit<MapGroup, "cells">[] = protos.slice(0, NAMED_PROTOS).map((owner, index) => ({ ...owner, kind: "proto", tone: SKY[index]! }));
  const rest = protos.slice(NAMED_PROTOS);
  const none = owners.get(":none");
  // The volumes of no Proto that a container still has join the smaller Protos: one colour for them all.
  if (rest.length || none) {
    const gathered = [...rest, ...(none ? [none] : [])];
    groups.push({
      key: rest.length ? ":others" : ":none",
      kind: rest.length ? "others" : "none",
      bytes: gathered.reduce((sum, owner) => sum + owner.bytes, 0),
      volumes: gathered.reduce((sum, owner) => sum + owner.volumes, 0),
      unknown: gathered.reduce((sum, owner) => sum + owner.unknown, 0),
      tone: SKY[Math.min(groups.length, SKY.length - 1)]!,
    });
  }
  const orphans = owners.get(":orphans");
  if (orphans) groups.push({ key: ":orphans", kind: "orphans", ...orphans, tone: "bad" });
  groups.sort(bySize);

  const total = groups.reduce((sum, group) => sum + group.bytes, 0);
  const shares = share(groups.map((group) => group.bytes), total, cells);
  const placed = groups.map((group, index) => ({ ...group, cells: shares[index]! }));
  return {
    total,
    cellBytes: total > 0 ? total / cells : 0,
    groups: placed,
    cells: total > 0 ? placed.flatMap((group) => Array<string>(group.cells).fill(group.key)) : Array<null>(cells).fill(null),
  };
}

/**
 * The squares of each part of a whole, by the largest remainders: they add up to the squares, and a
 * part with any byte gets at least one, taken from the largest part, so that a small Proto is seen.
 */
function share(parts: number[], total: number, cells: number): number[] {
  if (total <= 0) return parts.map(() => 0);
  const exact = parts.map((part) => (part / total) * cells);
  const counts = exact.map(Math.floor);
  const order = exact.map((value, index) => ({ index, rest: value - Math.floor(value) })).sort((a, b) => b.rest - a.rest || a.index - b.index);
  for (let left = cells - counts.reduce((sum, count) => sum + count, 0), at = 0; left > 0; left--, at++) counts[order[at % order.length]!.index]!++;
  for (const [index, part] of parts.entries()) {
    if (part <= 0 || counts[index]! > 0) continue;
    const largest = counts.indexOf(Math.max(...counts));
    if (counts[largest]! <= 1) break;
    counts[largest]!--;
    counts[index] = 1;
  }
  return counts;
}

/** The group a volume is drawn in on the map, or null when it is in none. */
export function groupOf(map: VolumeMap, volume: Volume): MapGroup | null {
  const owner = ownerOf(volume);
  return map.groups.find((group) => group.key === owner) ?? map.groups.find((group) => group.kind === "others" || group.kind === "none") ?? null;
}

/** The squares of the bar of a volume beside its size: its share of the largest, at least one; none when its size is unknown. */
export function barCells(size: number | null, largest: number, cells = BAR_CELLS): number {
  if (size === null || size <= 0 || largest <= 0) return 0;
  return Math.min(cells, Math.max(1, Math.round((size / largest) * cells)));
}

/** The fill of each colour of the map, written out whole for Tailwind. */
export const TONE_FILL: Record<MapTone, string> = {
  "sky-4": "bg-sky-4",
  "sky-3": "bg-sky-3",
  "sky-2": "bg-sky-2",
  "sky-1": "bg-sky-1",
  bad: "bg-bad",
};
