import type { HistoryRange } from "../../shared/metrics";

const BYTE_UNITS = ["B", "KB", "MB", "GB", "TB"];

/** A size in bytes, in powers of 1000 like the disk tools: 1.5 GB. */
export function formatBytes(bytes: number): string {
  let value = bytes;
  let unit = 0;
  while (value >= 1000 && unit < BYTE_UNITS.length - 1) {
    value /= 1000;
    unit++;
  }
  return `${value.toFixed(value < 10 && unit > 0 ? 1 : 0)} ${BYTE_UNITS[unit]}`;
}

/** A part of a whole, as a percentage: 0% of nothing. */
export function formatShare(part: number, whole: number): string {
  return formatPercent(whole > 0 ? part / whole : 0);
}

/** A share from 0 to 1, as a percentage. */
export function formatPercent(share: number): string {
  const percent = share * 100;
  return `${percent.toFixed(percent < 10 ? 1 : 0)}%`;
}

/** A moment, from the CLI in ISO 8601 or in milliseconds, in the time of the Device: "3 Oct 2026, 03:00". */
export function formatMoment(moment: string | number): string {
  const date = new Date(moment);
  return Number.isNaN(date.getTime()) ? String(moment) : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** A duration in seconds: "42 s", "3 min 12 s". */
export function formatDuration(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const rest = Math.floor(seconds % 60);
  return minutes ? `${minutes} min ${rest} s` : `${rest} s`;
}

/** A time on the axis of a chart: the hour for a day or less, the day for a week. */
export function formatTick(at: number, range: HistoryRange): string {
  const date = new Date(at);
  if (range === "7d") return date.toLocaleDateString(undefined, { weekday: "short" });
  return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

/** A time in a tooltip: the day too for a week. */
export function formatTime(at: number, range: HistoryRange): string {
  const date = new Date(at);
  const time = date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  return range === "7d" ? `${date.toLocaleDateString(undefined, { weekday: "short", day: "numeric" })} ${time}` : time;
}
