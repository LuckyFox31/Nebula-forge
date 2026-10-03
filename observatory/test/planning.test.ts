import { describe, expect, it } from "vitest";
import { fromOnCalendar, nextRuns, type Planning, toOnCalendar } from "../shared/planning.ts";
import { describePlanning } from "../src/lib/planning-phrase.ts";

const iso = (times: number[]) => times.map((time) => new Date(time).toISOString());

describe("Planning to OnCalendar= and back", () => {
  const cases: [Planning, string][] = [
    [{ mode: "hourly", minute: 15 }, "*-*-* *:15:00"],
    [{ mode: "hourly", minute: 0 }, "*-*-* *:00:00"],
    [{ mode: "daily", hour: 3, minute: 0 }, "*-*-* 03:00:00"],
    [{ mode: "daily", hour: 23, minute: 59 }, "*-*-* 23:59:00"],
    [{ mode: "weekly", days: ["Mon", "Thu"], hour: 8, minute: 30 }, "Mon,Thu *-*-* 08:30:00"],
    [{ mode: "weekly", days: ["Sun"], hour: 0, minute: 5 }, "Sun *-*-* 00:05:00"],
    [{ mode: "monthly", day: 1, hour: 4, minute: 0 }, "*-*-01 04:00:00"],
    [{ mode: "monthly", day: 31, hour: 12, minute: 45 }, "*-*-31 12:45:00"],
  ];

  it.each(cases)("writes %j as %s, and reads it back", (planning, expression) => {
    expect(toOnCalendar(planning)).toBe(expression);
    expect(fromOnCalendar(expression)).toEqual(planning);
  });

  it("writes the days of the week in their order, whatever the order they were chosen in", () => {
    expect(toOnCalendar({ mode: "weekly", days: ["Thu", "Mon", "Thu"], hour: 8, minute: 30 })).toBe("Mon,Thu *-*-* 08:30:00");
  });

  it.each([
    "daily",
    "*-*-* 3:00",
    "*-*-* 03:00",
    "*-*-* 03:00:30",
    "Thu,Mon *-*-* 08:30:00",
    "Mon..Fri *-*-* 09:00:00",
    "*-*-* 09..18:00:00",
    "*-*-* *:0/15:00",
    "*-01-01 00:00:00",
    "*-*-32 00:00:00",
    "*-*-* 24:00:00",
    "*-*-* 03:00:00 Europe/Paris",
    "",
  ])("leaves %j to the Advanced mode: no simple mode writes it back the same", (expression) => {
    expect(fromOnCalendar(expression)).toBeNull();
  });
});

describe("next runs", () => {
  const NOON_UTC = Date.UTC(2026, 9, 3, 12); // Saturday 3 October 2026

  it("comes every hour at the minute, in any time zone", () => {
    expect(iso(nextRuns({ mode: "hourly", minute: 15 }, NOON_UTC, "Asia/Kolkata", 3))).toEqual([
      // 17:30 in Kolkata (UTC+5:30): the next :15 is 18:15, 12:45 UTC.
      "2026-10-03T12:45:00.000Z",
      "2026-10-03T13:45:00.000Z",
      "2026-10-03T14:45:00.000Z",
    ]);
  });

  it("comes every day at the time of the time zone, not of UTC", () => {
    expect(iso(nextRuns({ mode: "daily", hour: 3, minute: 0 }, NOON_UTC, "Europe/Paris", 2))).toEqual([
      "2026-10-04T01:00:00.000Z",
      "2026-10-05T01:00:00.000Z",
    ]);
    expect(iso(nextRuns({ mode: "daily", hour: 3, minute: 0 }, NOON_UTC, "America/New_York", 1))).toEqual(["2026-10-04T07:00:00.000Z"]);
  });

  it("comes later the same day when the time has not passed yet, never at the very instant", () => {
    expect(iso(nextRuns({ mode: "daily", hour: 18, minute: 0 }, NOON_UTC, "UTC", 1))).toEqual(["2026-10-03T18:00:00.000Z"]);
    expect(iso(nextRuns({ mode: "daily", hour: 12, minute: 0 }, NOON_UTC, "UTC", 1))).toEqual(["2026-10-04T12:00:00.000Z"]);
  });

  it("comes on the chosen days of the week only", () => {
    expect(iso(nextRuns({ mode: "weekly", days: ["Mon", "Thu"], hour: 8, minute: 30 }, NOON_UTC, "UTC", 3))).toEqual([
      "2026-10-05T08:30:00.000Z",
      "2026-10-08T08:30:00.000Z",
      "2026-10-12T08:30:00.000Z",
    ]);
  });

  it("skips the months without the day: the 31st comes in months of 31 days only", () => {
    expect(iso(nextRuns({ mode: "monthly", day: 31, hour: 0, minute: 0 }, NOON_UTC, "UTC", 3))).toEqual([
      "2026-10-31T00:00:00.000Z",
      "2026-12-31T00:00:00.000Z",
      "2027-01-31T00:00:00.000Z",
    ]);
  });

  it("comes on the 29th of February in leap years only", () => {
    const planning: Planning = { mode: "monthly", day: 29, hour: 6, minute: 0 };
    expect(iso(nextRuns(planning, Date.UTC(2028, 0, 30), "UTC", 1))).toEqual(["2028-02-29T06:00:00.000Z"]);
    expect(iso(nextRuns(planning, Date.UTC(2027, 0, 30), "UTC", 1))).toEqual(["2027-03-29T06:00:00.000Z"]);
  });

  it("skips a time that does not exist on the day the clocks go forward, as systemd does", () => {
    // Europe/Paris goes from 02:00 to 03:00 on 29 March 2026.
    expect(iso(nextRuns({ mode: "daily", hour: 2, minute: 30 }, Date.UTC(2026, 2, 28, 12), "Europe/Paris", 2))).toEqual([
      "2026-03-30T00:30:00.000Z",
      "2026-03-31T00:30:00.000Z",
    ]);
  });

  it("comes once, at its first occurrence, on a time that happens twice when the clocks go back", () => {
    // Europe/Paris goes from 03:00 back to 02:00 on 25 October 2026: 02:30 happens at 00:30 and 01:30 UTC.
    expect(iso(nextRuns({ mode: "daily", hour: 2, minute: 30 }, Date.UTC(2026, 9, 24, 12), "Europe/Paris", 3))).toEqual([
      "2026-10-25T00:30:00.000Z",
      "2026-10-26T01:30:00.000Z",
      "2026-10-27T01:30:00.000Z",
    ]);
  });

  it("keeps every hourly run across the change of the clocks, one per hour of the wall clock", () => {
    expect(iso(nextRuns({ mode: "hourly", minute: 15 }, Date.UTC(2026, 2, 29, 0, 20), "Europe/Paris", 2))).toEqual([
      // 01:20 in Paris: 01:15 has passed, 02:15 does not exist, 03:15 is the first.
      "2026-03-29T01:15:00.000Z",
      "2026-03-29T02:15:00.000Z",
    ]);
  });
});

describe("readable Planning", () => {
  const weekly: Planning = { mode: "weekly", days: ["Thu", "Mon"], hour: 3, minute: 0 };

  it.each([
    ["en", "Every Monday and Thursday at 03:00"],
    ["fr", "Chaque lundi et jeudi à 03:00"],
    ["es", "Cada lunes y jueves a las 03:00"],
    ["de", "Jeden Montag und Donnerstag um 03:00 Uhr"],
  ] as const)("says some days of the week in %s", (locale, phrase) => {
    expect(describePlanning(weekly, locale)).toBe(phrase);
  });

  it.each([
    ["en", "Every hour at minute 15", "Every day at 08:30", "Every month on day 31 at 23:05"],
    ["fr", "Toutes les heures à la minute 15", "Tous les jours à 08:30", "Chaque mois le 31 à 23:05"],
    ["es", "Cada hora en el minuto 15", "Cada día a las 08:30", "Cada mes el día 31 a las 23:05"],
    ["de", "Jede Stunde zur Minute 15", "Jeden Tag um 08:30 Uhr", "Jeden Monat am 31. um 23:05 Uhr"],
  ] as const)("says every hour, day and month in %s", (locale, hourly, daily, monthly) => {
    expect(describePlanning({ mode: "hourly", minute: 15 }, locale)).toBe(hourly);
    expect(describePlanning({ mode: "daily", hour: 8, minute: 30 }, locale)).toBe(daily);
    expect(describePlanning({ mode: "monthly", day: 31, hour: 23, minute: 5 }, locale)).toBe(monthly);
  });

  it("says every day when all seven days are chosen", () => {
    const all: Planning = { mode: "weekly", days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], hour: 7, minute: 0 };
    expect(describePlanning(all, "en")).toBe("Every day at 07:00");
  });
});
