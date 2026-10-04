// Shared by the interface and the demo mode: the Planning of a Pulsar, when it repeats, in the simple
// modes of the picker, and the OnCalendar= expression of systemd it stands for (the schedule of the
// CLI). An expression no simple mode writes back exactly the same stays in the Advanced mode, as is:
// only the server judges it (systemd-analyze, in the CLI).

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;
export type Weekday = (typeof WEEKDAYS)[number];

export type Planning =
  /** Every hour, at a minute. */
  | { mode: "hourly"; minute: number }
  /** Every day, at a time. */
  | { mode: "daily"; hour: number; minute: number }
  /** On some days of the week, at a time. */
  | { mode: "weekly"; days: Weekday[]; hour: number; minute: number }
  /** Every month on a day, at a time: a month without that day is skipped, as systemd does. */
  | { mode: "monthly"; day: number; hour: number; minute: number };

export type PlanningMode = Planning["mode"];
export const PLANNING_MODES: readonly PlanningMode[] = ["hourly", "daily", "weekly", "monthly"];

/** Two digits: 03, 30. */
export const pad = (value: number) => String(value).padStart(2, "0");

/** The days in the order of the week, each once. */
export function sortDays(days: readonly Weekday[]): Weekday[] {
  return WEEKDAYS.filter((day) => days.includes(day));
}

/** The OnCalendar= expression of a Planning, in the time zone of Nebula. */
export function toOnCalendar(planning: Planning): string {
  switch (planning.mode) {
    case "hourly":
      return `*-*-* *:${pad(planning.minute)}:00`;
    case "daily":
      return `*-*-* ${pad(planning.hour)}:${pad(planning.minute)}:00`;
    case "weekly":
      return `${sortDays(planning.days).join(",")} *-*-* ${pad(planning.hour)}:${pad(planning.minute)}:00`;
    case "monthly":
      return `*-*-${pad(planning.day)} ${pad(planning.hour)}:${pad(planning.minute)}:00`;
  }
}

const HOURLY = /^\*-\*-\* \*:(\d{2}):00$/;
const DAILY = /^\*-\*-\* (\d{2}):(\d{2}):00$/;
const WEEKLY = /^([A-Z][a-z]{2}(?:,[A-Z][a-z]{2})*) \*-\*-\* (\d{2}):(\d{2}):00$/;
const MONTHLY = /^\*-\*-(\d{2}) (\d{2}):(\d{2}):00$/;

/** The Planning of an OnCalendar= expression; null when it is for the Advanced mode. */
export function fromOnCalendar(expression: string): Planning | null {
  const planning = parse(expression);
  return planning && valid(planning) && toOnCalendar(planning) === expression ? planning : null;
}

function parse(expression: string): Planning | null {
  let match: RegExpExecArray | null;
  if ((match = HOURLY.exec(expression))) return { mode: "hourly", minute: Number(match[1]) };
  if ((match = DAILY.exec(expression))) return { mode: "daily", hour: Number(match[1]), minute: Number(match[2]) };
  if ((match = WEEKLY.exec(expression))) {
    const days = match[1]!.split(",");
    if (!days.every((day): day is Weekday => (WEEKDAYS as readonly string[]).includes(day))) return null;
    return { mode: "weekly", days, hour: Number(match[2]), minute: Number(match[3]) };
  }
  if ((match = MONTHLY.exec(expression))) {
    return { mode: "monthly", day: Number(match[1]), hour: Number(match[2]), minute: Number(match[3]) };
  }
  return null;
}

/** Whether every value of a Planning is one systemd takes. */
export function valid(planning: Planning): boolean {
  const inRange = (value: number, max: number, min = 0) => Number.isInteger(value) && value >= min && value <= max;
  if (!inRange(planning.minute, 59)) return false;
  if (planning.mode === "hourly") return true;
  if (!inRange(planning.hour, 23)) return false;
  if (planning.mode === "weekly") return planning.days.length > 0;
  if (planning.mode === "monthly") return inRange(planning.day, 31, 1);
  return true;
}

// Times of the wall clock are kept as milliseconds "as if UTC": Date.UTC of their fields.
const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const formatters = new Map<string, Intl.DateTimeFormat>();

/** The time of the wall clock of a time zone at an instant. */
export function wallClock(instant: number, timeZone: string): number {
  let formatter = formatters.get(timeZone);
  if (!formatter) {
    formatter = new Intl.DateTimeFormat("en-US", {
      timeZone,
      hourCycle: "h23",
      year: "numeric",
      month: "numeric",
      day: "numeric",
      hour: "numeric",
      minute: "numeric",
      second: "numeric",
    });
    formatters.set(timeZone, formatter);
  }
  const parts = Object.fromEntries(formatter.formatToParts(instant).map((part) => [part.type, Number(part.value)]));
  return Date.UTC(parts.year!, parts.month! - 1, parts.day!, parts.hour!, parts.minute!, parts.second!);
}

/**
 * The instants a time of the wall clock happens at, in order: none when the clocks skip it, two when
 * they go back over it. Assumes at most one change of the clocks within half a day of it.
 */
export function instantsOf(wall: number, timeZone: string): number[] {
  const offsets = new Set([wallClock(wall - 12 * HOUR, timeZone) - (wall - 12 * HOUR), wallClock(wall + 12 * HOUR, timeZone) - (wall + 12 * HOUR)]);
  return [...offsets].map((offset) => wall - offset).filter((instant) => wallClock(instant, timeZone) === wall).sort((a, b) => a - b);
}

/** The times of the wall clock a Planning comes at on a day (given at its midnight). */
function timesOfDay(planning: Planning, midnight: number): number[] {
  const date = new Date(midnight);
  switch (planning.mode) {
    case "hourly":
      return Array.from({ length: 24 }, (_, hour) => midnight + hour * HOUR + planning.minute * MINUTE);
    case "weekly": {
      const weekday = WEEKDAYS[(date.getUTCDay() + 6) % 7]!;
      if (!planning.days.includes(weekday)) return [];
      break;
    }
    case "monthly":
      if (date.getUTCDate() !== planning.day) return [];
      break;
  }
  return [midnight + planning.hour * HOUR + planning.minute * MINUTE];
}

/**
 * The next count instants a Planning comes at after an instant (never at it), in a time zone, as
 * systemd computes them: by the wall clock of the time zone. A time the clocks skip is skipped that
 * day; a time they go back over comes once, at its first occurrence after the instant.
 */
export function nextRuns(planning: Planning, after: number, timeZone: string, count: number): number[] {
  const runs: number[] = [];
  const start = wallClock(after, timeZone);
  let midnight = start - (start % DAY);
  // Four years and a day: enough for the 29th of February.
  for (let days = 0; runs.length < count && days <= 4 * 366 + 1; days++, midnight += DAY) {
    for (const wall of timesOfDay(planning, midnight)) {
      if (wall <= start) continue;
      const instant = instantsOf(wall, timeZone).find((candidate) => candidate > after);
      if (instant !== undefined) runs.push(instant);
      if (runs.length === count) break;
    }
  }
  return runs;
}
