// The reading of the ten-cell gauge of Equinox (CellGauge): how many cells a value fills, and the
// tone they take as it nears its maximum. Pure, without Vue, so that the overview, the Inbox, the
// list of the Protos and the tabs of a Proto read a memory, a disk or a share the same way.
import { NEAR_MEMORY_LIMIT } from "../../shared/protos.ts";

/** The number of cells of a gauge. */
export const GAUGE_CELLS = 10;

/**
 * The tone of the filled cells: the third level of the sky while all is well, warn near the
 * maximum, bad at the maximum or beyond.
 */
export type GaugeTone = "normal" | "warn" | "bad";

/** Where the tones change, as shares of the maximum. */
export interface GaugeThresholds {
  /** From this share on, the cells turn warn: 90 %, the threshold of a Proto near its ceiling. */
  warnAt?: number;
  /** From this share on, the cells turn bad: the maximum itself by default. */
  badAt?: number;
}

/** What a gauge shows of a value. */
export interface GaugeReading {
  /** The share of the maximum, between 0 and 1 (beyond the maximum counts as full). */
  ratio: number;
  /** How many of the ten cells are filled. */
  filled: number;
  tone: GaugeTone;
}

/**
 * Reads a value against its maximum. The cells are rounded to the nearest (1.5 of 4 GB fills four),
 * but a value above zero always fills one, so that it never reads as nothing; a maximum unknown or
 * zero gives an empty gauge.
 */
export function readGauge(value: number, max: number, thresholds: GaugeThresholds = {}): GaugeReading {
  const { warnAt = NEAR_MEMORY_LIMIT, badAt = 1 } = thresholds;
  if (!Number.isFinite(value) || !Number.isFinite(max) || max <= 0 || value <= 0) {
    return { ratio: 0, filled: 0, tone: "normal" };
  }
  const share = value / max;
  const ratio = Math.min(share, 1);
  const filled = Math.min(GAUGE_CELLS, Math.max(1, Math.round(ratio * GAUGE_CELLS)));
  const tone: GaugeTone = share >= badAt ? "bad" : share >= warnAt ? "warn" : "normal";
  return { ratio, filled, tone };
}
