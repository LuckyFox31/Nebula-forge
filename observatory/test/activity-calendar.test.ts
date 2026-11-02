import { describe, expect, it } from "vitest";
import { dayBefore, dayIn, groupByDay, weekFigures } from "../src/lib/activity-calendar.ts";

// The days of the Activity page: the figures of the week, and the journal grouped by day.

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
