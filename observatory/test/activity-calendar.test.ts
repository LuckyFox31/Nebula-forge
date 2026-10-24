import { describe, expect, it } from "vitest";
import { dayBefore, dayIn, groupByDay, levelOf, weekFigures, yearCalendar } from "../src/lib/activity-calendar.ts";

// The calendar of the Activity page: the year of today day by day, and the journal grouped by day.

const DAYS = {
  today: "2026-10-23",
  kept: "2026-07-25",
  days: [
    { day: "2026-07-26", count: 2, refusals: 0 },
    { day: "2026-10-19", count: 8, refusals: 1 },
    { day: "2026-10-22", count: 3, refusals: 0 },
    { day: "2026-10-23", count: 4, refusals: 2 },
  ],
};

describe("yearCalendar", () => {
  const calendar = yearCalendar(DAYS);
  const cell = (day: string) => calendar.cells.find((candidate) => candidate.day === day)!;

  it("draws the year in weeks from Monday to Sunday, the days of the years around outside", () => {
    // 1 January 2026 is a Thursday: the first column starts on Monday 29 December 2025.
    expect(calendar.year).toBe(2026);
    expect(calendar.weeks).toBe(53);
    expect(calendar.cells).toHaveLength(53 * 7);
    expect(calendar.cells[0]).toMatchObject({ day: "2025-12-29", state: "outside" });
    expect(calendar.cells[3]).toMatchObject({ day: "2026-01-01", state: "purged" });
    expect(calendar.cells.at(-1)).toMatchObject({ day: "2027-01-03", state: "outside" });
  });

  it("tells the days kept, those no longer kept and those to come, with today marked", () => {
    expect(cell("2026-07-24").state).toBe("purged");
    expect(cell("2026-07-25")).toMatchObject({ state: "kept", count: 0, level: 0 });
    expect(cell("2026-07-26")).toMatchObject({ state: "kept", count: 2, level: 1 });
    expect(cell("2026-10-19")).toMatchObject({ count: 8, refusals: 1, level: 4 });
    expect(cell("2026-10-23")).toMatchObject({ count: 4, refusals: 2, level: 2, today: true });
    expect(cell("2026-10-24")).toMatchObject({ state: "future", count: 0, today: false });
    expect(calendar.refusalDays).toBe(2);
  });

  it("labels each month above the week of its first day, or the next when that week is mostly the month before", () => {
    // January starts on a Thursday (week 0 holds 4 days of it); February on a Sunday: the week after.
    expect(calendar.months[0]).toEqual({ month: 0, week: 0 });
    expect(calendar.months[1]).toEqual({ month: 1, week: 5 });
    expect(calendar.months).toHaveLength(12);
  });

  it("draws a year of 54 weeks when it needs them", () => {
    // 2040 starts on a Sunday and is a leap year: it ends on a Monday, 54 columns.
    expect(yearCalendar({ today: "2040-03-01", kept: "2039-12-02", days: [] }).weeks).toBe(54);
  });
});

describe("levelOf", () => {
  it("gives nothing 0, and the others from 1 to 4 against the busiest day", () => {
    expect(levelOf(0, 10)).toBe(0);
    expect(levelOf(1, 10)).toBe(1);
    expect(levelOf(5, 10)).toBe(2);
    expect(levelOf(10, 10)).toBe(4);
  });
});

describe("weekFigures", () => {
  it("adds the entries and the refusals since the Monday of today", () => {
    expect(weekFigures(DAYS)).toEqual({ actions: 15, refusals: 3 });
  });
});

describe("the days of the journal", () => {
  it("are those of the time zone of the server, grouped as the entries come", () => {
    const entries = [
      { at: Date.UTC(2026, 9, 23, 19), id: 3 },
      { at: Date.UTC(2026, 9, 22, 22, 30), id: 2 },
      { at: Date.UTC(2026, 9, 22, 21, 30), id: 1 },
    ];
    expect(dayIn(entries[1]!.at, "Europe/Paris")).toBe("2026-10-23");
    expect(groupByDay(entries, "Europe/Paris").map((group) => [group.day, group.entries.map((entry) => entry.id)])).toEqual([
      ["2026-10-23", [3, 2]],
      ["2026-10-22", [1]],
    ]);
    expect(dayBefore("2026-03-01")).toBe("2026-02-28");
  });
});
