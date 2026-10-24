import type { ActivityEntry, ActivityOrigin } from "../shared/activity.ts";

// The older Activity of the demo mode (spec #195): a few actions a day over the 90 days the journal keeps, busier on
// weekdays and in the last month, with a refusal of the warden now and then, so that the calendar of the Activity page
// has colours, refusals and days not kept, and the journal pages to load. Seeded: the same history every time.

const HOUR = 60 * 60 * 1000;
const DAY = 24 * HOUR;

type Seeded = Omit<ActivityEntry, "id" | "origin"> & { origin?: ActivityOrigin };

/** What a day of the demo may hold, each picked at random. */
const ORDINARY: Omit<Seeded, "at">[] = [
  { action: "restart", proto: "shop", service: "web", result: "succeeded", error: null },
  { action: "start", proto: "atlas", service: null, result: "succeeded", error: null },
  { action: "stop", proto: "blog", service: null, result: "succeeded", error: null },
  { action: "session-restart", proto: "notes", service: null, result: "succeeded", error: null },
  { action: "expose", proto: "shop", service: "api", origin: "session", result: "succeeded", error: null },
  { action: "pulsar-run", proto: "shop", service: null, pulsar: "deps-update", result: "succeeded", error: null },
  { action: "env-set", proto: "shop", service: null, variable: "SMTP_HOST", result: "succeeded", error: null },
  { action: "docker-clean", proto: null, service: null, result: "succeeded", error: null },
  { action: "chart-create", proto: "atlas", service: null, origin: "session", chart: "architecture", result: "succeeded", error: null },
  { action: "restart", proto: "atlas", service: "tiles", result: "failed", error: 'could not restart atlas: service "tiles" exited with code 137' },
];

/** A refusal of the warden, on some days. */
const REFUSAL: Omit<Seeded, "at"> = {
  action: "docker",
  proto: "atlas",
  service: "tiles",
  origin: "docker",
  result: "failed",
  error: "the container atlas-tiles-1 of atlas is refused: network_mode: puts the container on the network of the server; remove it",
};

/** The actions of the demo from 88 days ago to 2 days ago, oldest first. */
export function pastActivity(now: number): Seeded[] {
  let seed = 11;
  const random = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };
  const entries: Seeded[] = [];
  for (let ago = 88; ago >= 2; ago--) {
    const day = now - ago * DAY;
    const weekend = new Date(day).getDay() % 6 === 0;
    const count = Math.floor(random() * (weekend ? 4 : 12)) + (ago < 30 ? 4 : 1);
    for (let index = 0; index < count; index++) {
      const entry = ORDINARY[Math.floor(random() * ORDINARY.length)]!;
      entries.push({ ...entry, at: day - Math.floor(random() * 14 * HOUR) });
    }
    if (random() < 0.12) entries.push({ ...REFUSAL, at: day - 3 * HOUR });
  }
  return entries.sort((a, b) => a.at - b.at);
}
