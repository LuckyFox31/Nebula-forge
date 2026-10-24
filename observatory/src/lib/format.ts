import type { HistoryRange } from "../../shared/metrics";
import { currentLocale } from "@/i18n";

// Dates, numbers, sizes and durations, formatted with Intl in the language of the interface.

const BYTE_UNITS = ["byte", "kilobyte", "megabyte", "gigabyte", "terabyte"] as const;

function unit(value: number, name: string, digits = 0): string {
  return new Intl.NumberFormat(currentLocale(), { style: "unit", unit: name, unitDisplay: "short", maximumFractionDigits: digits }).format(value);
}

/** A size in bytes, in powers of 1000 like the disk tools: 1.5 GB, 1,5 Go. */
export function formatBytes(bytes: number): string {
  let value = bytes;
  let index = 0;
  while (value >= 1000 && index < BYTE_UNITS.length - 1) {
    value /= 1000;
    index++;
  }
  return unit(value, BYTE_UNITS[index]!, value < 10 && index > 0 ? 1 : 0);
}

/** A part of a whole, as a percentage: 0% of nothing. */
export function formatShare(part: number, whole: number): string {
  return formatPercent(whole > 0 ? part / whole : 0);
}

/** A share from 0 to 1, as a percentage. */
export function formatPercent(share: number): string {
  return new Intl.NumberFormat(currentLocale(), { style: "percent", maximumFractionDigits: share < 0.1 ? 1 : 0 }).format(share);
}

/** Names in a sentence: "shop and blog", "shop et blog". */
export function formatList(names: string[]): string {
  return new Intl.ListFormat(currentLocale(), { type: "conjunction" }).format(names);
}

/** A whole number: 1,234 or 1 234. */
export function formatNumber(value: number): string {
  return new Intl.NumberFormat(currentLocale()).format(value);
}

/** A moment, from the CLI in ISO 8601 or in milliseconds, in the time of the Device: "3 Oct 2026, 03:00". */
export function formatMoment(moment: string | number, timeZone?: string): string {
  const date = new Date(moment);
  return Number.isNaN(date.getTime())
    ? String(moment)
    : date.toLocaleString(currentLocale(), { dateStyle: "medium", timeStyle: "short", timeZone });
}

/** A time of the day: "15:28", "3:28 PM". */
export function formatClock(at: number): string {
  return new Date(at).toLocaleTimeString(currentLocale(), { hour: "2-digit", minute: "2-digit" });
}

/** How long ago, or in how long: "5 minutes ago", "il y a 5 minutes", "in 2 hours". */
export function formatRelative(at: number, now = Date.now()): string {
  const seconds = Math.round((at - now) / 1000);
  const format = new Intl.RelativeTimeFormat(currentLocale(), { numeric: "auto" });
  const steps: [Intl.RelativeTimeFormatUnit, number][] = [
    ["second", 60],
    ["minute", 60],
    ["hour", 24],
    ["day", 30],
    ["month", 12],
  ];
  let value = seconds;
  for (const [name, size] of steps) {
    if (Math.abs(value) < size) return format.format(name === "second" && Math.abs(value) < 10 ? 0 : value, name);
    value = Math.round(value / size);
  }
  return format.format(value, "year");
}

/**
 * A span of time in seconds, in its largest whole unit: "12 days", "5 hours", "3 minutes" (long, in a
 * sentence: how long the server has been running), or "12 d", "5 hr", "3 min" (short, a figure).
 */
export function formatSpan(seconds: number, display: "long" | "short" = "long"): string {
  const steps: [string, number][] = [
    ["day", 86_400],
    ["hour", 3600],
    ["minute", 60],
  ];
  for (const [name, size] of steps) {
    if (seconds >= size) {
      return new Intl.NumberFormat(currentLocale(), { style: "unit", unit: name, unitDisplay: display, maximumFractionDigits: 0 }).format(
        Math.floor(seconds / size),
      );
    }
  }
  return new Intl.NumberFormat(currentLocale(), { style: "unit", unit: "minute", unitDisplay: display }).format(Math.max(0, Math.ceil(seconds / 60)));
}

/** A duration in seconds: "42 s", "3 min 12 s". */
export function formatDuration(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const rest = Math.floor(seconds % 60);
  return minutes ? `${unit(minutes, "minute")} ${unit(rest, "second")}` : unit(rest, "second");
}

/** A time on the axis of a chart: the hour for a day or less, the day for a week. */
export function formatTick(at: number, range: HistoryRange): string {
  const date = new Date(at);
  if (range === "7d") return date.toLocaleDateString(currentLocale(), { weekday: "short" });
  return date.toLocaleTimeString(currentLocale(), { hour: "2-digit", minute: "2-digit" });
}

/** A time in a tooltip: the day too for a week. */
export function formatTime(at: number, range: HistoryRange): string {
  const date = new Date(at);
  const time = date.toLocaleTimeString(currentLocale(), { hour: "2-digit", minute: "2-digit" });
  return range === "7d" ? `${date.toLocaleDateString(currentLocale(), { weekday: "short", day: "numeric" })} ${time}` : time;
}
