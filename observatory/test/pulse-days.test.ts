import { describe, expect, it } from "vitest";
import type { PulseSummary } from "../shared/pulsars.ts";
import { lastRan, pulseDays, pulseMoment, pulseTone, pullRequestNumber, toneCounts } from "../src/lib/pulse-days.ts";
import { pulse } from "./fake-nebula.ts";

// The Pulses of a Proto in its tab Pulsars (#205): the frieze of 90 days, the strip of the list, a moment in words.

const ZONE = "Europe/Paris";
/** Friday 23 October 2026, 21:42 in Paris. */
const NOW = Date.parse("2026-10-23T19:42:00Z");
const at = (iso: string, fields: Partial<PulseSummary> = {}) => pulse({ id: `shop.nightly.${iso}`, started: iso, ...fields });

describe("frieze of the Pulses", () => {
  it("has a square per day, 90 in all, the oldest on the left and today the last", () => {
    const days = pulseDays([], NOW, ZONE);
    expect(days).toHaveLength(90);
    expect(days.at(-1)).toEqual({ day: "2026-10-23", tone: null, count: 0 });
    expect(days[0]!.day).toBe("2026-07-26");
  });

  it("colours a day by the worst Pulse that ran in it: failed over quota over passed", () => {
    const days = pulseDays(
      [
        at("2026-10-23T01:00:00Z"),
        at("2026-10-23T02:00:00Z", { status: "quota" }),
        at("2026-10-22T01:00:00Z", { status: "quota" }),
        at("2026-10-22T02:00:00Z", { status: "timeout" }),
        at("2026-10-21T01:00:00Z", { status: "skipped" }),
        at("2026-10-21T02:00:00Z"),
        at("2026-10-20T01:00:00Z", { status: "skipped" }),
      ],
      NOW,
      ZONE,
    );
    expect(days.slice(-4).map(({ tone, count }) => [tone, count])).toEqual([
      ["skipped", 1],
      ["ok", 2],
      ["bad", 2],
      ["quota", 2],
    ]);
  });

  it("counts a Pulse in the day of the server, not of UTC", () => {
    // 23:30 UTC on the 22nd is 01:30 in Paris on the 23rd.
    const days = pulseDays([at("2026-10-22T23:30:00Z")], NOW, ZONE);
    expect(days.at(-1)!.count).toBe(1);
    expect(days.at(-2)!.count).toBe(0);
  });

  it("leaves out a Pulse older than its days, or whose start cannot be read", () => {
    const days = pulseDays([at("2026-07-25T12:00:00Z"), at("not a date")], NOW, ZONE);
    expect(days.every((day) => day.count === 0)).toBe(true);
  });

  it("goes through a change of time without losing or doubling a day", () => {
    // Paris leaves summer time on 25 October 2026.
    const days = pulseDays([], Date.parse("2026-10-26T12:00:00Z"), ZONE, 4);
    expect(days.map((day) => day.day)).toEqual(["2026-10-23", "2026-10-24", "2026-10-25", "2026-10-26"]);
  });
});

describe("tones of the Pulses", () => {
  it("tells a failure, a timeout, the quota and a skipped Pulse apart, an unknown status as skipped", () => {
    expect(["success", "failure", "timeout", "quota", "skipped", "newer"].map(pulseTone)).toEqual(["ok", "bad", "bad", "quota", "skipped", "skipped"]);
  });

  it("counts the Pulses by tone", () => {
    expect(toneCounts([at("a"), at("b", { status: "failure" }), at("c", { status: "timeout" }), at("d", { status: "skipped" })])).toEqual({
      ok: 1,
      quota: 0,
      bad: 2,
      skipped: 1,
    });
  });
});

describe("strip of a Pulsar", () => {
  it("keeps its last 12 Pulses that ran, the oldest on the left, without those of another Pulsar", () => {
    const pulses = [
      at("s", { status: "skipped" }),
      at("other", { pulsar: "audit" }),
      ...Array.from({ length: 14 }, (_, index) => at(`ran.${index}`)),
    ];
    const strip = lastRan(pulses, "nightly");
    expect(strip).toHaveLength(12);
    expect(strip[0]!.started).toBe("ran.11");
    expect(strip.at(-1)!.started).toBe("ran.0");
  });
});

describe("moment of a Pulse", () => {
  it("says today, yesterday and tomorrow in words, with the time of the server", () => {
    expect(pulseMoment(Date.parse("2026-10-23T01:00:00Z"), NOW, ZONE, "en-GB")).toEqual({ relative: "today", date: "Fri", time: "03:00" });
    expect(pulseMoment(Date.parse("2026-10-22T01:00:00Z"), NOW, ZONE, "en-GB").relative).toBe("yesterday");
    expect(pulseMoment(Date.parse("2026-10-24T04:00:00Z"), NOW, ZONE, "en-GB").relative).toBe("tomorrow");
  });

  it("gives the weekday within six days, else the date, and the year only when not this one", () => {
    expect(pulseMoment(Date.parse("2026-10-20T01:00:00Z"), NOW, ZONE, "en-GB")).toEqual({ relative: null, date: "Tue", time: "03:00" });
    expect(pulseMoment(Date.parse("2026-10-05T04:00:00Z"), NOW, ZONE, "en-GB")).toEqual({ relative: null, date: "Mon 5 Oct", time: "06:00" });
    expect(pulseMoment(Date.parse("2025-12-29T05:00:00Z"), NOW, ZONE, "en-GB").date).toMatch(/^Mon,? 29 Dec 2025$/);
  });
});

describe("number of a pull request", () => {
  it("reads it from the address on GitHub", () => {
    expect(pullRequestNumber("https://github.com/my-protos/shop/pull/42")).toBe(42);
    expect(pullRequestNumber("https://github.com/my-protos/shop")).toBeNull();
  });
});
