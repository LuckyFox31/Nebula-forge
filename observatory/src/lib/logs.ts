// The lines of the logs a page keeps and shows: no Vue here, the tests read it as is.

/** The most lines a page keeps: the oldest go first, so that a chatty service never fills the phone. */
export const KEPT_LINES = 5000;

/** The lines with the added ones at their end, the last KEPT_LINES only. */
export function appendLines(lines: readonly string[], added: readonly string[], kept = KEPT_LINES): string[] {
  const all = [...lines, ...added];
  return all.length > kept ? all.slice(all.length - kept) : all;
}

/** The lines that hold the filter, whatever their case; all of them for an empty filter. */
export function filterLines(lines: readonly string[], filter: string): readonly string[] {
  const needle = filter.trim().toLowerCase();
  return needle ? lines.filter((line) => line.toLowerCase().includes(needle)) : lines;
}

/** The level a line of the logs says it is, from its first words. */
export type LogLevel = "info" | "warn" | "error";

/** A line of the logs as the viewer draws it: its time and its level when it starts with them, then the rest. */
export interface LogLine {
  /** The time of day it starts with, "21:41:02"; null without one. */
  time: string | null;
  /** null when it says none. */
  level: LogLevel | null;
  /** The line without its time, nor its level when it is a word apart. */
  message: string;
}

// A time at the start of a line: an ISO 8601 date and time (most loggers), or a bare time of day; the
// date is dropped, the seconds kept. A date and time with its zone is told in the time zone asked.
const LEADING_TIME = /^\[?((?:\d{4}-\d{2}-\d{2}[T ])?(\d{2}:\d{2}:\d{2})(?:[.,]\d+)?(Z|[+-]\d{2}:?\d{2})?)\]?\s+/;

/** The time of day of an instant in a time zone, on 24 hours with its seconds. */
function clockIn(at: number, timeZone: string): string {
  return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23", timeZone }).format(at);
}
// The level, as a word of its own at the start of the rest: "WARN ", "[error]", "level=warn", "warning:".
const LEVEL = /^(?:\[|level=|lvl=)?(trace|debug|info|notice|warn|warning|err|error|fatal|critical|crit|panic)(?:\]|:)?(?=\s|$)/i;

const LEVELS: Record<string, LogLevel> = {
  trace: "info",
  debug: "info",
  info: "info",
  notice: "info",
  warn: "warn",
  warning: "warn",
  err: "error",
  error: "error",
  fatal: "error",
  critical: "error",
  crit: "error",
  panic: "error",
};

/**
 * Reads the time and the level a line of the logs starts with, as most services write them; a line
 * without them is a message alone. The level is a word of its own at the start (after the time),
 * never a word in the middle of the message: "0 errors" says nothing. timeZone: the zone a full date
 * and time with its own zone is told in (that of the server, as every time of the Observatory);
 * without it, or without a zone in the line, the time as written.
 */
export function readLogLine(line: string, timeZone?: string): LogLine {
  let rest = line;
  let time: string | null = null;
  const timed = LEADING_TIME.exec(rest);
  if (timed) {
    const instant = timed[3] && timeZone && timed[1]!.length > 10 ? Date.parse(timed[1]!.replace(" ", "T")) : NaN;
    time = Number.isNaN(instant) ? timed[2]! : clockIn(instant, timeZone!);
    rest = rest.slice(timed[0].length);
  }
  const leveled = LEVEL.exec(rest);
  if (!leveled) return { time, level: null, message: rest };
  return { time, level: LEVELS[leveled[1]!.toLowerCase()]!, message: rest.slice(leveled[0].length).trimStart() };
}

/**
 * The columns of the lines in the viewer, as CSS grid templates: the time and the level only when a line
 * has one, so that the logs of a service that writes neither (a bare PHP server) take the whole width.
 * On a phone the level has no column: it colours the message only.
 */
export function logColumns(lines: readonly LogLine[]): { phone: string; wide: string; time: boolean; level: boolean } {
  const time = lines.some((line) => line.time !== null);
  const level = lines.some((line) => line.level !== null);
  const message = "minmax(0, 1fr)";
  return {
    phone: [time && "62px", message].filter(Boolean).join(" "),
    wide: [time && "76px", level && "52px", message].filter(Boolean).join(" "),
    time,
    level,
  };
}
