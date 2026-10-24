import { PULSE_DAYS, type PulseStatus, type PulseSummary } from "../../shared/pulsars.ts";
import { DAY_MS } from "../../shared/time.ts";
import { dayBefore, dayIn } from "./activity-calendar.ts";

// The Pulses of a Proto in its tab Pulsars (spec #195, mockup Proto-pulsars), without Vue: the frieze of
// the last 90 days of a Pulsar, a square per day of the time zone of the server, coloured by what its
// Pulses gave (passed, stopped by the quota of Claude, failed); the strip of its last Pulses in the list;
// and the moment of a Pulse or of the next one in words ("Today 03:00", "Mon 20 Oct 06:00").

/**
 * What a Pulse gave, as a square draws it: ok (passed, in the sky), quota (stopped by the usage limit of
 * Claude, in warn), bad (failed or out of time, as the Inbox counts a failure), skipped (empty: during
 * the global pause, or while another Pulse of the Pulsar ran).
 */
export type PulseTone = "ok" | "quota" | "bad" | "skipped";

/** The tones, worst last: a day takes the worst tone of the Pulses that ran in it. */
export const PULSE_TONES: readonly PulseTone[] = ["skipped", "ok", "quota", "bad"];

const TONE_OF: Record<PulseStatus, PulseTone> = {
  success: "ok",
  failure: "bad",
  timeout: "bad",
  quota: "quota",
  skipped: "skipped",
};

/** The tone of a status; an unknown one, from a newer CLI, as a skipped Pulse: told neither passed nor failed. */
export function pulseTone(status: string): PulseTone {
  return TONE_OF[status as PulseStatus] ?? "skipped";
}

/** A day of the frieze. */
export interface PulseDay {
  /** YYYY-MM-DD, in the time zone of the server. */
  day: string;
  /** The worst tone of its Pulses; skipped when they were all skipped; null without any Pulse. */
  tone: PulseTone | null;
  /** How many Pulses started that day, skipped ones included. */
  count: number;
}

/**
 * The frieze of some Pulses: one square per day, the oldest on the left, today the last, `days` days in
 * all (PULSE_DAYS: as long as the CLI keeps the reports). A Pulse counts in the day it started in, in the
 * time zone of the server; one whose start cannot be read, or that falls outside the days, in none.
 */
export function pulseDays(pulses: PulseSummary[], now: number, timeZone: string, days = PULSE_DAYS): PulseDay[] {
  const list: PulseDay[] = [];
  let day = dayIn(now, timeZone);
  for (let index = 0; index < days; index++) {
    list.unshift({ day, tone: null, count: 0 });
    day = dayBefore(day);
  }
  const byDay = new Map(list.map((cell) => [cell.day, cell]));
  for (const pulse of pulses) {
    const started = Date.parse(pulse.started);
    if (Number.isNaN(started)) continue;
    const cell = byDay.get(dayIn(started, timeZone));
    if (!cell) continue;
    cell.count++;
    const tone = pulseTone(pulse.status);
    if (cell.tone === null || PULSE_TONES.indexOf(tone) > PULSE_TONES.indexOf(cell.tone)) cell.tone = tone;
  }
  return list;
}

/** How many Pulses gave each tone: what a frieze or a strip says to a reader. */
export function toneCounts(pulses: PulseSummary[]): Record<PulseTone, number> {
  const counts: Record<PulseTone, number> = { ok: 0, quota: 0, bad: 0, skipped: 0 };
  for (const pulse of pulses) counts[pulseTone(pulse.status)]++;
  return counts;
}

/** How many squares the strip of a Pulsar in the list shows. */
export const STRIP_PULSES = 12;

/**
 * The strip of a Pulsar in the list: its last Pulses that ran (skipped ones left out, as the mockup
 * draws them), STRIP_PULSES at most, the oldest on the left. The Pulses come newest first, as the CLI
 * lists them.
 */
export function lastRan(pulses: PulseSummary[], pulsar: string, count = STRIP_PULSES): PulseSummary[] {
  return pulses
    .filter((pulse) => pulse.pulsar === pulsar && pulse.status !== "skipped")
    .slice(0, count)
    .reverse();
}

/** A moment in words, in parts the interface puts in a sentence: "Today" + "03:00", or "Mon 20 Oct" + "06:00". */
export interface PulseMoment {
  /** The day said in words, when it is today, yesterday or tomorrow; else null and the date says it. */
  relative: "today" | "yesterday" | "tomorrow" | null;
  /** The day: its weekday within six days of today, either way ("Tue"), else its date ("Mon 20 Oct", the year when not this one). */
  date: string;
  /** The time of the day: "03:00". */
  time: string;
}

/** The moment of a Pulse, or of the next one, in the time zone of the server and the language of the interface. */
export function pulseMoment(at: number, now: number, timeZone: string, locale: string): PulseMoment {
  const day = dayIn(at, timeZone);
  const today = dayIn(now, timeZone);
  const apart = Math.round((Date.parse(`${day}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / DAY_MS);
  const relative = apart === 0 ? "today" : apart === -1 ? "yesterday" : apart === 1 ? "tomorrow" : null;
  const near = Math.abs(apart) <= 6;
  const sameYear = day.slice(0, 4) === today.slice(0, 4);
  const date = new Intl.DateTimeFormat(locale, {
    timeZone,
    weekday: "short",
    ...(near ? {} : { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) }),
  }).format(at);
  const time = new Intl.DateTimeFormat(locale, { timeZone, hour: "2-digit", minute: "2-digit" }).format(at);
  return { relative, date, time };
}

/** The number of a pull request from its address on GitHub ("…/pull/42" → 42); null for another address. */
export function pullRequestNumber(url: string): number | null {
  const match = /\/pull\/(\d+)\/?$/.exec(url);
  return match ? Number(match[1]) : null;
}
