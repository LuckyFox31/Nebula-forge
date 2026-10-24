import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import { type ActivityDays, type ActivityEntry, type ActivityPage, isRefusal } from "../shared/activity.ts";
import { installFakeNebula } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The journal of the Activity page (spec #195): a page at a time, filtered on the server, and counted per day over the
// retention, the refusals apart.

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

let directory: string;
let store: Store;
let activity: ActivityStore;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;
let clock: number;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-journal-"));
  savedEnv = { ...process.env };
  installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
  // Friday 23 October 2026, 21:42 in Paris (UTC+2).
  clock = Date.UTC(2026, 9, 23, 19, 42);
  app = createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    now: () => clock,
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: "https://code.example.com",
    metrics: noMetrics,
    timezone: "Europe/Paris",
  });
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

function request(path: string, cookie?: string) {
  const headers = new Headers({ Host: HOST });
  if (cookie) headers.set("Cookie", cookie);
  return app.request(`https://${HOST}${path}`, { headers });
}

async function signIn(): Promise<string> {
  const response = await app.request(`https://${HOST}/api/login`, {
    method: "POST",
    headers: { Host: HOST, "Content-Type": "application/json" },
    body: JSON.stringify({ password: vector.password }),
  });
  expect(response.status).toBe(200);
  return (response.headers.get("Set-Cookie") ?? "").split(";")[0]!;
}

async function page(cookie: string, query = ""): Promise<ActivityPage> {
  const response = await request(`/api/activity${query}`, cookie);
  expect(response.status).toBe(200);
  return (await response.json()) as ActivityPage;
}

type Entry = Parameters<ActivityStore["record"]>[0];

/** Writes an entry as the Observatory, the CLI or the warden would, minutes ago. */
function write(minutesAgo: number, entry: Partial<Entry> = {}) {
  return activity.record({ at: clock - minutesAgo * MINUTE, action: "start", proto: "shop", service: null, result: "succeeded", error: null, ...entry });
}

/** A journal with one of each: actions of the Observatory, refusals of the warden and of the guard, the Nursery, none on a Proto. */
function seed() {
  write(50, { action: "restart", proto: "shop" });
  write(40, { action: "restart", proto: "atlas", result: "failed", error: "exited with code 137" });
  write(35, { action: "docker", proto: "atlas", service: "tiles", origin: "docker", result: "failed", error: "network_mode: host is refused" });
  write(30, { action: "start", proto: "atlas", origin: "session", result: "failed", error: "the compose file of atlas is refused" });
  write(25, { action: "session-restart", proto: "nursery" });
  write(20, { action: "nebula", proto: null, origin: "nursery", result: "failed", error: "nebula proto show shop is refused in the Nursery" });
  write(15, { action: "create", proto: "sketch", origin: "nursery" });
  write(10, { action: "env-set", proto: "shop", variable: "SMTP_HOST" });
  write(5, { action: "docker-clean", proto: null });
  write(1, { action: "pulsars-pause-all", proto: null });
}

describe("the journal of Activity", () => {
  it("needs a session, for its pages as for its days", async () => {
    expect((await request("/api/activity?limit=30")).status).toBe(401);
    expect((await request("/api/activity/days")).status).toBe(401);
  });

  it("gives the newest 1000 entries at once without a page asked, as before", async () => {
    const cookie = await signIn();
    for (let index = 0; index < 40; index++) write(index);
    const answer = await page(cookie);
    expect(answer.entries).toHaveLength(40);
    expect(answer.next).toBeNull();
  });

  it("gives 30 entries a page, newest first, each page after the cursor of the one before, without a gap or a repeat", async () => {
    const cookie = await signIn();
    // The CLI writes in the journal too: two entries at the same moment, ordered by id.
    for (let index = 0; index < 64; index++) write(Math.floor(index / 2) + 1, { service: `s${index}` });
    const first = await page(cookie, "?limit=30");
    expect(first.entries).toHaveLength(30);
    expect(first.next).not.toBeNull();
    const second = await page(cookie, `?limit=30&after=${first.next}`);
    const third = await page(cookie, `?limit=30&after=${second.next}`);
    expect(third.entries).toHaveLength(4);
    expect(third.next).toBeNull();
    const all = [...first.entries, ...second.entries, ...third.entries];
    expect(new Set(all.map((entry) => entry.id)).size).toBe(64);
    const times = all.map((entry) => entry.at);
    expect(times).toEqual([...times].sort((a, b) => b - a));
    expect(first.counts.all).toBe(64);
  });

  it("gives the oldest first when asked, a page after the other", async () => {
    const cookie = await signIn();
    for (let index = 0; index < 5; index++) write(index + 1, { service: `s${index}` });
    const first = await page(cookie, "?limit=3&order=oldest");
    expect(first.entries.map((entry) => entry.service)).toEqual(["s4", "s3", "s2"]);
    const second = await page(cookie, `?limit=3&order=oldest&after=${first.next}`);
    expect(second.entries.map((entry) => entry.service)).toEqual(["s1", "s0"]);
    expect(second.next).toBeNull();
  });

  it("filters by Proto, the Nursery and the entries on no Proto included", async () => {
    const cookie = await signIn();
    seed();
    const actions = async (query: string) => (await page(cookie, `?limit=30&${query}`)).entries.map((entry) => entry.action);
    expect(await actions("proto=atlas")).toEqual(["start", "docker", "restart"]);
    // Its session, and the commands it asked for on no Proto; not the Proto it created, which is sketch's.
    expect(await actions("proto=nursery")).toEqual(["nebula", "session-restart"]);
    expect(await actions("proto=:none")).toEqual(["pulsars-pause-all", "docker-clean"]);
    expect(await actions("proto=nowhere")).toEqual([]);
  });

  it("filters by origin, by action and by result, the refusals alone included", async () => {
    const cookie = await signIn();
    seed();
    const actions = async (query: string) => (await page(cookie, `?limit=30&${query}`)).entries.map((entry) => entry.action);
    expect(await actions("origin=nursery")).toEqual(["create", "nebula"]);
    expect(await actions("origin=observatory")).toEqual(["pulsars-pause-all", "docker-clean", "env-set", "session-restart", "restart", "restart"]);
    expect(await actions("action=restart")).toEqual(["restart", "restart"]);
    expect(await actions("result=succeeded")).toHaveLength(6);
    expect(await actions("result=failed")).toEqual(["nebula", "start", "docker", "restart"]);
    // The failure of a restart of the Observatory is no refusal; the warden's and the guard's are.
    expect(await actions("result=refused")).toEqual(["nebula", "start", "docker"]);
    expect(await actions("proto=atlas&result=refused&origin=docker")).toEqual(["docker"]);
  });

  it("counts each result under the other filters, and offers what the journal holds", async () => {
    const cookie = await signIn();
    seed();
    const all = await page(cookie, "?limit=2&result=refused");
    expect(all.counts).toEqual({ all: 10, succeeded: 6, failed: 4, refused: 3 });
    expect((await page(cookie, "?limit=2&proto=atlas")).counts).toEqual({ all: 3, succeeded: 0, failed: 3, refused: 2 });
    expect(all.facets.protos).toEqual(["atlas", "nursery", "shop", "sketch", ":none"]);
    expect(all.facets.origins).toEqual(["observatory", "docker", "session", "nursery"]);
    expect(all.facets.actions).toEqual(["start", "restart", "session-restart", "create", "docker-clean", "pulsars-pause-all", "env-set", "docker", "nebula"]);
  });

  it("keeps giving the name of a variable, never a value", async () => {
    const cookie = await signIn();
    seed();
    const [entry] = (await page(cookie, "?limit=30&action=env-set")).entries as ActivityEntry[];
    expect(entry).toMatchObject({ action: "env-set", variable: "SMTP_HOST", error: null });
    expect(Object.keys(entry!)).not.toContain("value");
  });

  it("refuses a page it cannot read", async () => {
    const cookie = await signIn();
    for (const query of ["limit=0", "limit=101", "limit=abc", "after=12", "order=sideways", "origin=moon", "action=launch", "result=maybe", "proto="]) {
      const response = await request(`/api/activity?${query}`, cookie);
      expect(response.status, query).toBe(400);
    }
  });

  it("counts the entries per day over the 90 days in the time zone of the server, the refusals apart", async () => {
    const cookie = await signIn();
    seed();
    // 23:30 in Paris on Thursday 22 October is 21:30 UTC: Thursday, not Friday.
    activity.record({ at: Date.UTC(2026, 9, 22, 21, 30), action: "docker", proto: "shop", service: null, origin: "docker", result: "failed", error: "refused" });
    activity.record({ at: Date.UTC(2026, 9, 22, 22, 30), action: "stop", proto: "shop", service: null, result: "succeeded", error: null });
    activity.record({ at: clock - 89 * DAY, action: "stop", proto: "shop", service: null, result: "succeeded", error: null });
    activity.record({ at: clock - 91 * DAY, action: "stop", proto: "shop", service: null, result: "succeeded", error: null });
    const response = await request("/api/activity/days", cookie);
    expect(response.status).toBe(200);
    const days = (await response.json()) as ActivityDays;
    expect(days.today).toBe("2026-10-23");
    expect(days.kept).toBe("2026-07-25");
    expect(days.timezone).toBe("Europe/Paris");
    expect(days.days).toEqual([
      { day: "2026-07-26", count: 1, refusals: 0 },
      { day: "2026-10-22", count: 1, refusals: 1 },
      { day: "2026-10-23", count: 11, refusals: 3 },
    ]);
  });
});

describe("a refusal", () => {
  it("is a request to Docker or a command the warden refused, or a compose file the guard refused away from the Observatory", () => {
    expect(isRefusal({ action: "docker", origin: "docker", result: "failed" })).toBe(true);
    expect(isRefusal({ action: "nebula", origin: "session", result: "failed" })).toBe(true);
    expect(isRefusal({ action: "nebula", origin: "session", result: "succeeded" })).toBe(false);
    expect(isRefusal({ action: "expose", origin: "cli", result: "failed" })).toBe(true);
    expect(isRefusal({ action: "expose", origin: "observatory", result: "failed" })).toBe(false);
    expect(isRefusal({ action: "env-set", origin: "cli", result: "failed" })).toBe(false);
  });
});
