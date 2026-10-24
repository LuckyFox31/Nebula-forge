import type { ActivityDays, ActivityEntry } from "../../shared/activity.ts";
import { DAY_MS } from "../../shared/time.ts";

// The calendar of the Activity page (spec #195), without Vue: the year of today drawn day by day, a column per week from
// Monday to Sunday, each day kept by the journal coloured by how much happened, those with a refusal marked, those older
// than the retention outlined as not kept, those to come greyed; the figures of the week for the headline; and the
// journal grouped by day. Every day is a YYYY-MM-DD of the time zone of the server, as the server counts them.

/** What a cell of the calendar draws: no day of the year, a day to come, a day the journal no longer keeps, or a kept one. */
export type CalendarState = "outside" | "future" | "purged" | "kept";

export interface CalendarCell {
  /** YYYY-MM-DD; that of a day of the year before or after, for an outside cell. */
  day: string;
  state: CalendarState;
  /** The entries of a kept day; 0 otherwise. */
  count: number;
  /** The refusals among them. */
  refusals: number;
  /** How much happened, from 0 (nothing) to 4, against the busiest kept day. */
  level: 0 | 1 | 2 | 3 | 4;
  today: boolean;
}

export interface YearCalendar {
  year: number;
  /** A column per week, from the Monday on or before 1 January to the Sunday on or after 31 December. */
  weeks: number;
  /** Column by column, Monday to Sunday: weeks × 7 cells. */
  cells: CalendarCell[];
  /** The column each month is labelled at, by its index from 0 (January). */
  months: { month: number; week: number }[];
  /** The kept days with a refusal. */
  refusalDays: number;
}


/** The moment, at midnight UTC, of a YYYY-MM-DD. */
function dateOf(day: string): number {
  const [year, month, date] = day.split("-").map(Number) as [number, number, number];
  return Date.UTC(year, month - 1, date);
}

/** The YYYY-MM-DD of a moment at midnight UTC. */
function dayAt(moment: number): string {
  return new Date(moment).toISOString().slice(0, 10);
}

/** The day of the week of a moment at midnight UTC, from 0 (Monday) to 6 (Sunday). */
function weekday(moment: number): number {
  return (new Date(moment).getUTCDay() + 6) % 7;
}

/** How much happened on a day, from 1 to 4, against the busiest: 0 for nothing. */
export function levelOf(count: number, busiest: number): CalendarCell["level"] {
  if (count <= 0 || busiest <= 0) return 0;
  return Math.min(4, Math.max(1, Math.ceil((4 * count) / busiest))) as CalendarCell["level"];
}

/** The year of today, day by day, from the counts of the server. */
export function yearCalendar({ today, kept, days }: Pick<ActivityDays, "today" | "kept" | "days">): YearCalendar {
  const year = Number(today.slice(0, 4));
  const first = Date.UTC(year, 0, 1);
  const last = Date.UTC(year, 11, 31);
  const start = first - weekday(first) * DAY_MS;
  const end = last + (6 - weekday(last)) * DAY_MS;
  const weeks = Math.round((end - start) / DAY_MS + 1) / 7;
  const byDay = new Map(days.map((day) => [day.day, day]));
  const busiest = Math.max(0, ...days.filter((day) => day.day >= kept && day.day <= today).map((day) => day.count));
  const cells: CalendarCell[] = [];
  let refusalDays = 0;
  for (let moment = start; moment <= end; moment += DAY_MS) {
    const day = dayAt(moment);
    const seen = byDay.get(day);
    const state: CalendarState = moment < first || moment > last ? "outside" : day > today ? "future" : day < kept ? "purged" : "kept";
    const count = state === "kept" ? (seen?.count ?? 0) : 0;
    const refusals = state === "kept" ? (seen?.refusals ?? 0) : 0;
    if (refusals > 0) refusalDays++;
    cells.push({ day, state, count, refusals, level: levelOf(count, busiest), today: day === today });
  }
  // A month is labelled above the week of its first day, or the next one when that week is mostly the month before.
  const months = Array.from({ length: 12 }, (_, month) => {
    const moment = Date.UTC(year, month, 1);
    const index = Math.round((moment - start) / DAY_MS);
    return { month, week: Math.min(weeks - 1, Math.floor(index / 7) + (weekday(moment) > 3 ? 1 : 0)) };
  });
  return { year, weeks, cells, months, refusalDays };
}

/** The entries and the refusals of the week of today, since Monday: the headline of the page. */
export function weekFigures({ today, days }: Pick<ActivityDays, "today" | "days">): { actions: number; refusals: number } {
  const monday = dayAt(dateOf(today) - weekday(dateOf(today)) * DAY_MS);
  const week = days.filter((day) => day.day >= monday && day.day <= today);
  return { actions: week.reduce((sum, day) => sum + day.count, 0), refusals: week.reduce((sum, day) => sum + day.refusals, 0) };
}

/** The day before a YYYY-MM-DD. */
export function dayBefore(day: string): string {
  return dayAt(dateOf(day) - DAY_MS);
}

/** The YYYY-MM-DD of a moment in a time zone. */
export function dayIn(at: number, timeZone: string): string {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(at).map((part) => [part.type, part.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}`;
}

/** The entries of the journal by day, in their order: a group per day, as they come. */
export function groupByDay<T extends Pick<ActivityEntry, "at">>(entries: T[], timeZone: string): { day: string; entries: T[] }[] {
  const groups: { day: string; entries: T[] }[] = [];
  for (const entry of entries) {
    const day = dayIn(entry.at, timeZone);
    const group = groups.at(-1);
    if (group?.day === day) group.entries.push(entry);
    else groups.push({ day, entries: [entry] });
  }
  return groups;
}

/** A YYYY-MM-DD as a moment at noon UTC: formatted in UTC, it stays that day whatever the language. */
export function noonOf(day: string): number {
  return dateOf(day) + DAY_MS / 2;
}
