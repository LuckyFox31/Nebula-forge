// The drawings of the page Clean up, as cells: the bar of what a clean frees, a hundred cells shared
// between the unused images, the build cache and the stopped containers, and the disk of the server,
// sixty cells, now and after a clean. Pure, without Vue, so that the counts are tested apart from the
// page (test/clean.test.ts).

import { DAY_MS } from "../../shared/time.ts";

/** The cells of the bar of what a clean frees: each one a hundredth of it. */
export const FREED_CELLS = 100;

/** The cells of a drawing of the disk of the server. */
export const DISK_CELLS = 60;

/**
 * Shares cells between parts, in proportion, to the largest remainder so that they add up to the cells
 * exactly. A part above zero always has one cell, so that it never reads as nothing, taken from the
 * largest; nothing to share gives no cell at all.
 */
export function splitCells(parts: readonly number[], cells: number): number[] {
  const values = parts.map((part) => (Number.isFinite(part) && part > 0 ? part : 0));
  const total = values.reduce((sum, value) => sum + value, 0);
  if (total <= 0 || cells <= 0) return values.map(() => 0);
  const exact = values.map((value) => (value / total) * cells);
  const counts = exact.map(Math.floor);
  let left = cells - counts.reduce((sum, count) => sum + count, 0);
  const byRemainder = exact.map((value, index) => ({ index, remainder: value - Math.floor(value) })).sort((a, b) => b.remainder - a.remainder);
  for (const { index } of byRemainder) {
    if (left <= 0) break;
    counts[index]!++;
    left--;
  }
  // The smallest parts get a cell of their own, from the largest one.
  for (const [index, value] of values.entries()) {
    if (value <= 0 || counts[index]! > 0) continue;
    const largest = counts.indexOf(Math.max(...counts));
    if (counts[largest]! <= 1) break;
    counts[largest]!--;
    counts[index] = 1;
  }
  return counts;
}

/** A drawing of the disk: the cells used, of which the last ones a clean would free. */
export interface DiskCells {
  /** The cells the space used fills, those a clean frees included. */
  used: number;
  /** The last of the used cells, that a clean would free. */
  freeable: number;
}

/**
 * Draws the disk on cells: what is used, rounded to the nearest cell, and of it what a clean would free.
 * Something above zero always has a cell; the freeable part never exceeds the used one.
 */
export function diskCells(used: number, total: number, freeable: number, cells = DISK_CELLS): DiskCells {
  if (!(total > 0) || !(used > 0)) return { used: 0, freeable: 0 };
  const round = (value: number) => (value > 0 ? Math.max(1, Math.round((Math.min(value, total) / total) * cells)) : 0);
  const usedCells = Math.min(cells, round(used));
  return { used: usedCells, freeable: Math.min(usedCells, round(Math.min(freeable, used))) };
}

/** The day of a moment against today, in the time of the Device: 0 today, 1 yesterday, more before. */
export function daysAgo(at: number, now: number): number {
  const day = (moment: number) => {
    const date = new Date(moment);
    return Date.UTC(date.getFullYear(), date.getMonth(), date.getDate());
  };
  return Math.round((day(now) - day(at)) / DAY_MS);
}
