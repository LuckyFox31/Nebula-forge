import type { ActivityDays, ActivityEntry } from "../../shared/activity.ts";
import { DAY_MS } from "../../shared/time.ts";

// The days of the Activity page (spec #195), without Vue: the figures of the week for the headline, and the journal
// grouped by day. Every day is a YYYY-MM-DD of the time zone of the server, as the server counts them.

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
