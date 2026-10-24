import { describe, expect, it } from "vitest";
import { seedGuests } from "../demo/data.ts";
import { DEMO_TIMEZONE } from "../demo/state.ts";
import { durationEnd, type Guest } from "../shared/guests.ts";
import {
  dayOffset,
  ENDING_SOON_MS,
  filterCounts,
  guestStanding,
  matchesFilter,
  TIMELINE_DAYS,
  timelineRow,
  timelineTicks,
} from "../src/lib/guest-timeline.ts";

// The timeline of the page Guests and the standing of each access (spec #195, #209): the days of the
// next 30, in the time zone of Nebula, on the ends of the demo (today, in 7 days, permanent, ended).

const ZONE = "Europe/Paris";
const HOUR = 60 * 60 * 1000;
const DAY = 24 * HOUR;
// Saturday 24 October 2026, 16:00 in Paris (summer time, UTC+2).
const NOW = Date.parse("2026-10-24T14:00:00Z");

function guest(expiresAt: string | null, protos = ["shop"]): Guest {
  return { email: "g@example.org", protos, expiresAt };
}

/** The cells of a row, as one letter a day: a access, L last day, p permanent, . none. */
function letters(row: { cells: string[] }): string {
  return row.cells.map((cell) => ({ access: "a", last: "L", permanent: "p", none: "." })[cell]).join("");
}

describe("the row of a Guest on the timeline", () => {
  it("has 30 days, today first", () => {
    expect(timelineRow(guest(null), NOW, ZONE).cells).toHaveLength(TIMELINE_DAYS);
  });

  it("marks today as the last day of an access that ends tonight", () => {
    const row = timelineRow(guest("2026-10-24T21:00:00Z"), NOW, ZONE);
    expect(letters(row)).toBe("L" + ".".repeat(29));
    expect(row.lastDay).toBe(0);
  });

  it("counts days on the wall clock of Nebula: past midnight in Paris is tomorrow", () => {
    // 23:30 UTC is 01:30 on Sunday in Paris.
    expect(timelineRow(guest("2026-10-24T23:30:00Z"), NOW, ZONE).lastDay).toBe(1);
    expect(dayOffset(NOW, Date.parse("2026-10-24T21:59:00Z"), ZONE)).toBe(0);
    expect(dayOffset(NOW, Date.parse("2026-10-24T22:01:00Z"), ZONE)).toBe(1);
  });

  it("lights the days before the last day of an access that ends in 7 days", () => {
    const row = timelineRow(guest(new Date(NOW + 7 * DAY).toISOString()), NOW, ZONE);
    expect(letters(row)).toBe("aaaaaaaL" + ".".repeat(22));
    expect(row.lastDay).toBe(7);
  });

  it("fills every day of a permanent access, without a last day", () => {
    const row = timelineRow(guest(null), NOW, ZONE);
    expect(letters(row)).toBe("p".repeat(30));
    expect(row.lastDay).toBeNull();
  });

  it("leaves every day empty once the access has ended", () => {
    const row = timelineRow(guest(new Date(NOW - 2 * DAY).toISOString()), NOW, ZONE);
    expect(letters(row)).toBe(".".repeat(30));
    expect(row.lastDay).toBeNull();
  });

  it("lights all 30 days of an access that ends later, its last day beyond the timeline", () => {
    const row = timelineRow(guest(new Date(NOW + 45 * DAY).toISOString()), NOW, ZONE);
    expect(letters(row)).toBe("a".repeat(30));
    expect(row.lastDay).toBeNull();
    expect(timelineRow(guest(new Date(NOW + 29 * DAY).toISOString()), NOW, ZONE).lastDay).toBe(29);
  });
});

describe("the axis of the timeline", () => {
  it("marks today, then every 7 days, the last mark up to the end", () => {
    const ticks = timelineTicks(NOW, ZONE);
    expect(ticks.map((tick) => [tick.day, tick.span])).toEqual([
      [0, 7],
      [7, 7],
      [14, 7],
      [21, 9],
    ]);
    expect(ticks.map((tick) => new Date(tick.wall).toISOString().slice(0, 10))).toEqual(["2026-10-24", "2026-10-31", "2026-11-07", "2026-11-14"]);
  });
});

describe("how an access stands", () => {
  it("is ending soon under 3 days, active beyond and for good, expired after its end", () => {
    expect(guestStanding(guest(new Date(NOW + ENDING_SOON_MS - 1).toISOString()), NOW)).toBe("soon");
    expect(guestStanding(guest(new Date(NOW + ENDING_SOON_MS).toISOString()), NOW)).toBe("active");
    expect(guestStanding(guest(null), NOW)).toBe("active");
    expect(guestStanding(guest(new Date(NOW).toISOString()), NOW)).toBe("expired");
  });

  it("filters With access with those ending soon, and counts each filter", () => {
    const soon = guest(new Date(NOW + HOUR).toISOString());
    expect(matchesFilter(soon, "active", NOW)).toBe(true);
    expect(matchesFilter(soon, "soon", NOW)).toBe(true);
    expect(matchesFilter(soon, "expired", NOW)).toBe(false);
    const guests = seedGuests(NOW).guests;
    expect(filterCounts(guests, NOW)).toEqual({ all: 4, active: 3, soon: 1, expired: 1 });
  });
});

describe("the Guests of the demo", () => {
  it("draw today, in 7 days, permanent and ended, whatever the time of the day", () => {
    // Days of summer time in Paris (UTC+2), the clocks going back on 25 October within the week.
    for (const day of [20, 24]) for (const hour of [0, 1, 6, 12, 19, 21, 22, 23]) {
      const now = Date.parse(`2026-10-${day}T${String(hour).padStart(2, "0")}:30:00+02:00`);
      const rows = seedGuests(now).guests.map((each) => timelineRow(each, now, DEMO_TIMEZONE));
      expect(rows.map((row) => row.lastDay)).toEqual([7, null, null, 0]);
      expect(letters(rows[1]!)).toBe("p".repeat(30));
      expect(letters(rows[2]!)).toBe(".".repeat(30));
    }
  });
});

describe("the end of a length of access", () => {
  it("counts hours and weeks from now, months on the wall clock, and none for good", () => {
    expect(durationEnd("24h", NOW, ZONE)).toBe(NOW + DAY);
    expect(durationEnd("1w", NOW, ZONE)).toBe(NOW + 7 * DAY);
    // A month later is 24 November, 16:00 in Paris: winter time, UTC+1.
    expect(new Date(durationEnd("1m", NOW, ZONE)!).toISOString()).toBe("2026-11-24T15:00:00.000Z");
    expect(durationEnd("permanent", NOW, ZONE)).toBeNull();
  });
});
