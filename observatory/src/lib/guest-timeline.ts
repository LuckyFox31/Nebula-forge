import { type Guest, isActive } from "../../shared/guests.ts";
import { wallClock } from "../../shared/planning.ts";
import { DAY_MS } from "../../shared/time.ts";

// The access of the Guests over the next 30 days, as the page Guests draws it (spec #195): one row of
// day cells per Guest, from today in the time zone of Nebula, each day with access, its last day, or a
// permanent access; and how each Guest stands (with access, ending soon, expired) for the filters and
// the status chips. Pure, so that it is tested without the interface (test/guest-timeline.test.ts).


/** How many days the timeline shows, today included. */
export const TIMELINE_DAYS = 30;

/** An access that ends sooner than this, from now, is "ending soon": three days. */
export const ENDING_SOON_MS = 3 * DAY_MS;

/** A day of the timeline of a Guest: with access, its last day, within a permanent access, or none. */
export type DayCell = "access" | "last" | "permanent" | "none";

/** How the access of a Guest stands now. */
export type GuestStanding = "active" | "soon" | "expired";

/** The filters of the list of the Guests, in the order the page shows them. */
export const GUEST_FILTERS = ["all", "active", "soon", "expired"] as const;
export type GuestFilter = (typeof GUEST_FILTERS)[number];

/** The day of the wall clock of a time zone an instant falls on, counted in days since 1970. */
function wallDay(instant: number, timeZone: string): number {
  return Math.floor(wallClock(instant, timeZone) / DAY_MS);
}

/** How many days of the wall clock of Nebula from one instant to another: 0 the same day, -2 two days before. */
export function dayOffset(from: number, to: number, timeZone: string): number {
  return wallDay(to, timeZone) - wallDay(from, timeZone);
}

/** Expired, ending within ENDING_SOON_MS, or with access (a permanent access included). */
export function guestStanding(guest: Guest, now: number): GuestStanding {
  if (!isActive(guest, now)) return "expired";
  if (guest.expiresAt !== null && Date.parse(guest.expiresAt) - now < ENDING_SOON_MS) return "soon";
  return "active";
}

/** Whether a Guest shows under a filter: "active" keeps every Guest with access, ending soon included. */
export function matchesFilter(guest: Guest, filter: GuestFilter, now: number): boolean {
  const standing = guestStanding(guest, now);
  switch (filter) {
    case "all":
      return true;
    case "active":
      return standing !== "expired";
    default:
      return standing === filter;
  }
}

/** How many Guests each filter shows. */
export function filterCounts(guests: Guest[], now: number): Record<GuestFilter, number> {
  return Object.fromEntries(GUEST_FILTERS.map((filter) => [filter, guests.filter((guest) => matchesFilter(guest, filter, now)).length])) as Record<
    GuestFilter,
    number
  >;
}

/** The row of a Guest on the timeline. */
export interface TimelineRow {
  /** One cell per day, today first. */
  cells: DayCell[];
  /**
   * The day its access ends, from today (0 today), when it ends within the timeline; null for a
   * permanent access, an access that ends later, or one that has ended.
   */
  lastDay: number | null;
}

/**
 * The days of the access of a Guest from today, in the time zone of Nebula: every day before its last
 * day with access, its last day apart, nothing after; every day for a permanent access; nothing at all
 * once it has ended.
 */
export function timelineRow(guest: Guest, now: number, timeZone: string): TimelineRow {
  if (guest.expiresAt === null) return { cells: Array<DayCell>(TIMELINE_DAYS).fill("permanent"), lastDay: null };
  const end = Date.parse(guest.expiresAt);
  if (end <= now) return { cells: Array<DayCell>(TIMELINE_DAYS).fill("none"), lastDay: null };
  const last = dayOffset(now, end, timeZone);
  const cells = Array.from({ length: TIMELINE_DAYS }, (_, day): DayCell => (day < last ? "access" : day === last ? "last" : "none"));
  return { cells, lastDay: last < TIMELINE_DAYS ? last : null };
}

/** A mark of the axis of the timeline: the first day of each week from today. */
export interface TimelineTick {
  /** The day, from today. */
  day: number;
  /** How many days its label spans: 7, the last one up to the end of the timeline. */
  span: number;
  /** That day at midnight of the wall clock of Nebula, read as UTC: format it with timeZone "UTC". */
  wall: number;
}

/** The marks of the axis: today, then every 7 days. */
export function timelineTicks(now: number, timeZone: string): TimelineTick[] {
  const today = wallDay(now, timeZone) * DAY_MS;
  const ticks: TimelineTick[] = [];
  for (let day = 0; day < TIMELINE_DAYS; day += 7) {
    const span = day + 7 * 2 > TIMELINE_DAYS ? TIMELINE_DAYS - day : 7;
    ticks.push({ day, span, wall: today + day * DAY_MS });
    if (span !== 7) break;
  }
  return ticks;
}
