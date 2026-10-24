import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import { installFakeNebula, pulsar, pulse, report } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";
import type { ProtoPulses, PulseHistory, PulseStatus } from "../shared/pulsars.ts";

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
/** The time of the server in these tests: 12:30 UTC, half way through an hour. */
const NOW = Date.UTC(2026, 9, 2, 12, 30);
const HOUR = 60 * 60 * 1000;

let directory: string;
let store: Store;
let activity: ActivityStore;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;
let fake: ReturnType<typeof installFakeNebula>;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-pulsars-"));
  savedEnv = { ...process.env };
  fake = installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
  app = createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: "https://code.example.com",
    metrics: noMetrics,
    now: () => NOW,
  });
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

function request(path: string, init: { cookie?: string } = {}) {
  const headers = new Headers({ Host: HOST });
  if (init.cookie) headers.set("Cookie", init.cookie);
  return app.request(`https://${HOST}${path}`, { headers });
}

async function signIn() {
  const response = await app.request(`https://${HOST}/api/login`, {
    method: "POST",
    headers: { Host: HOST, "Content-Type": "application/json" },
    body: JSON.stringify({ password: vector.password }),
  });
  expect(response.status).toBe(200);
  return (response.headers.get("Set-Cookie") ?? "").split(";")[0]!;
}

describe("Pulsars of a Proto", () => {
  it("needs a session", async () => {
    expect((await request("/api/protos/shop/pulsars")).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });

  it("reads the Pulsars of the Proto, each with its last Pulse, through the CLI", async () => {
    const cookie = await signIn();
    const audit = pulsar({ name: "audit", kind: "claude", command: undefined, prompt: "Audit the code", model: "haiku", max_turns: 50 });
    fake.setPulsars([audit, pulsar({ enabled: false, next: null })]);
    // Newest first, as the CLI gives them: the first of each Pulsar is its last.
    fake.setPulses([
      pulse({ id: "shop.nightly.20261003T010000Z", status: "failure", exit_code: 1 }),
      pulse({ id: "shop.audit.20261002T020000Z", pulsar: "audit", kind: "claude", turns: 7 }),
      pulse({ id: "shop.nightly.20261002T010000Z" }),
    ]);

    const response = await request("/api/protos/shop/pulsars", { cookie });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({
      pulsars: [
        { ...audit, lastPulse: pulse({ id: "shop.audit.20261002T020000Z", pulsar: "audit", kind: "claude", turns: 7 }) },
        { ...pulsar({ enabled: false, next: null }), lastPulse: pulse({ id: "shop.nightly.20261003T010000Z", status: "failure", exit_code: 1 }) },
      ],
      paused: false,
    });
    // After "--", a name is never read as an option of the CLI.
    expect(fake.calls().sort()).toEqual(["pulsar list --json -- shop", "pulse list --json -- shop"]);
  });

  it("gives no last Pulse to a Pulsar that never ran", async () => {
    const cookie = await signIn();
    fake.setPulses([]);
    const { pulsars } = (await (await request("/api/protos/shop/pulsars", { cookie })).json()) as {
      pulsars: { lastPulse: unknown }[];
    };
    expect(pulsars[0]!.lastPulse).toBeNull();
  });

  it("tells when all the Pulsars are paused", async () => {
    const cookie = await signIn();
    fake.setPulsars([pulsar()], true);
    expect(await (await request("/api/protos/shop/pulsars", { cookie })).json()).toMatchObject({ paused: true });
  });

  it("gives the message of the CLI when it fails", async () => {
    const cookie = await signIn();
    fake.setFailure("no Proto named shop: see nebula proto list");
    const response = await request("/api/protos/shop/pulsars", { cookie });
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "no Proto named shop: see nebula proto list" });
  });

  it("refuses a CLI that prints no JSON", async () => {
    const cookie = await signIn();
    fake.setPulsars([]);
    fake.setReport("not JSON");
    // pulsar list prints JSON; an older CLI without pulse list would print anything else.
    process.env.FAKE_NEBULA_PULSES = process.env.FAKE_NEBULA_REPORT;
    const response = await request("/api/protos/shop/pulsars", { cookie });
    expect(response.status).toBe(502);
    expect(((await response.json()) as { error: string }).error).toContain("it printed no JSON");
  });

  it("writes nothing in Activity: it only reads", async () => {
    const cookie = await signIn();
    await request("/api/protos/shop/pulsars", { cookie });
    expect(activity.list(Date.now())).toEqual([]);
  });
});

describe("history of a Pulsar", () => {
  it("needs a session", async () => {
    expect((await request("/api/protos/shop/pulsars/nightly/pulses")).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });

  it("lists the Pulses of the Pulsar, newest first, skipped ones and their reason included", async () => {
    const cookie = await signIn();
    const pulses = [
      pulse({ id: "shop.nightly.20261003T010000Z", status: "skipped", reason: "overlap", duration: 0, exit_code: null }),
      pulse({ id: "shop.nightly.20261002T010000Z", pull_request: "https://github.com/my-protos/shop/pull/4" }),
    ];
    fake.setPulses(pulses);
    const response = await request("/api/protos/shop/pulsars/nightly/pulses", { cookie });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ pulses });
    expect(fake.calls()).toEqual(["pulse list --json -- shop nightly"]);
  });

  it("gives the message of the CLI when it fails", async () => {
    const cookie = await signIn();
    fake.setFailure("invalid name 'Night': see nebula pulsar list");
    const response = await request("/api/protos/shop/pulsars/Night/pulses", { cookie });
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "invalid name 'Night': see nebula pulsar list" });
  });
});

describe("Pulses of a Proto over 90 days", () => {
  const DAY = 24 * HOUR;
  /** A Pulse of shop that started some days before NOW. */
  const ago = (days: number, fields: Parameters<typeof pulse>[0] = {}) =>
    pulse({ id: `shop.${fields.pulsar ?? "nightly"}.${days}`, started: new Date(NOW - days * DAY).toISOString(), ...fields });

  it("needs a session", async () => {
    expect((await request("/api/protos/shop/pulses")).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });

  it("lists the Pulses of every Pulsar of the Proto over the last 90 days, newest first, through the CLI", async () => {
    const cookie = await signIn();
    const pulses = [
      ago(0.5, { status: "failure", exit_code: 1 }),
      ago(2, { pulsar: "audit", kind: "claude", status: "quota", turns: 3 }),
      ago(3, { status: "skipped", reason: "all Pulsars paused", duration: 0, exit_code: null }),
      ago(40, { pulsar: "gone", pull_request: "https://github.com/my-protos/shop/pull/4" }),
      ago(89.9),
    ];
    fake.setPulses(pulses);
    const response = await request("/api/protos/shop/pulses", { cookie });
    expect(response.status).toBe(200);
    expect((await response.json()) as ProtoPulses).toEqual({ days: 90, from: NOW - 90 * DAY, pulses });
    // After "--", a name is never read as an option of the CLI.
    expect(fake.calls()).toEqual(["pulse list --json -- shop"]);
  });

  it("leaves out the Pulses older than 90 days, and those whose start cannot be read", async () => {
    const cookie = await signIn();
    fake.setPulses([ago(1), ago(90.1), pulse({ id: "shop.nightly.unknown", started: "not a date" }), ago(120)]);
    const { pulses } = (await (await request("/api/protos/shop/pulses", { cookie })).json()) as ProtoPulses;
    expect(pulses.map((one) => one.id)).toEqual(["shop.nightly.1"]);
  });

  it("gives an empty list to a Proto without Pulses", async () => {
    const cookie = await signIn();
    fake.setPulses([]);
    expect(await (await request("/api/protos/shop/pulses", { cookie })).json()).toEqual({ days: 90, from: NOW - 90 * DAY, pulses: [] });
  });

  it("gives the message of the CLI when it fails, and writes nothing in Activity", async () => {
    const cookie = await signIn();
    fake.setFailure("no Proto named shop: see nebula proto list");
    const response = await request("/api/protos/shop/pulses", { cookie });
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "no Proto named shop: see nebula proto list" });
    expect(activity.list(Date.now())).toEqual([]);
  });
});

describe("report of a Pulse", () => {
  it("needs a session", async () => {
    expect((await request("/api/pulses/shop.nightly.20261002T010000Z")).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });

  it("gives the whole report of the Pulse: its output, the final message of Claude, its pull request", async () => {
    const cookie = await signIn();
    const claude = report({
      id: "shop.audit.20261002T020000Z",
      pulsar: "audit",
      kind: "claude",
      turns: 12,
      pull_request: "https://github.com/my-protos/shop/pull/7",
      output: "Updated 3 dependencies; the tests pass.",
    });
    fake.setReport(claude);
    const response = await request("/api/pulses/shop.audit.20261002T020000Z", { cookie });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ pulse: claude });
    expect(fake.calls()).toEqual(["pulse show --json -- shop.audit.20261002T020000Z"]);
  });

  it("gives the message of the CLI for an unknown Pulse", async () => {
    const cookie = await signIn();
    fake.setFailure("no Pulse 'shop.nightly.x': see nebula pulse list");
    const response = await request("/api/pulses/shop.nightly.x", { cookie });
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "no Pulse 'shop.nightly.x': see nebula pulse list" });
  });
});

describe("Pulsars of every Proto", () => {
  it("needs a session", async () => {
    expect((await request("/api/pulsars")).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });

  it("reads the Pulsars of every Proto, each with its last Pulse and its recent ones, through the CLI", async () => {
    const cookie = await signIn();
    const health = pulsar({ proto: "atlas", name: "health" });
    fake.setPulsars([pulsar(), health], true);
    // Newest first, as the CLI lists those of every Proto.
    const failed = pulse({ id: "atlas.health.3", proto: "atlas", pulsar: "health", status: "failure", exit_code: 1 });
    const skipped = pulse({ id: "atlas.health.2", proto: "atlas", pulsar: "health", status: "skipped", reason: "all the Pulsars were paused" });
    const own = pulse({ id: "shop.nightly.1" });
    fake.setPulses([failed, skipped, own]);

    const response = await request("/api/pulsars", { cookie });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({
      pulsars: [
        { ...pulsar(), lastPulse: own, recent: [own] },
        { ...health, lastPulse: failed, recent: [failed, skipped] },
      ],
      paused: true,
    });
    expect(fake.calls().sort()).toEqual(["pulsar list --json", "pulse list --json"]);
  });

  it("keeps the 10 last Pulses that ran, with the skipped ones between them, 50 at most", async () => {
    const cookie = await signIn();
    fake.setPulsars([pulsar()]);
    const ran = (index: number) => pulse({ id: `ran.${index}` });
    const skip = (index: number) => pulse({ id: `skip.${index}`, status: "skipped" });
    type Answer = { pulsars: { recent: { id: string }[] }[] };
    // 2 skipped, then 12 that ran: the 2 and the first 10.
    fake.setPulses([skip(1), skip(2), ...Array.from({ length: 12 }, (_, index) => ran(index))]);
    let answer = (await (await request("/api/pulsars", { cookie })).json()) as Answer;
    expect(answer.pulsars[0]!.recent.map((one) => one.id)).toEqual(["skip.1", "skip.2", ...Array.from({ length: 10 }, (_, index) => `ran.${index}`)]);

    // A long pause: 60 skipped, then one that ran, out of reach.
    fake.setPulses([...Array.from({ length: 60 }, (_, index) => skip(index)), ran(0)]);
    answer = (await (await request("/api/pulsars", { cookie })).json()) as Answer;
    expect(answer.pulsars[0]!.recent).toHaveLength(50);
  });

  it("gives an empty history to a Pulsar that never ran", async () => {
    const cookie = await signIn();
    fake.setPulsars([pulsar()]);
    fake.setPulses([]);
    expect(await (await request("/api/pulsars", { cookie })).json()).toEqual({
      pulsars: [{ ...pulsar(), lastPulse: null, recent: [] }],
      paused: false,
    });
  });
});

describe("Pulses of every Proto by hour (the sky)", () => {
  /** A Pulse of a Pulsar that started at a time, in UTC, with a status. */
  const at = (time: number, status: PulseStatus, proto = "atlas", name = "health") =>
    pulse({ id: `${proto}.${name}.${time}`, proto, pulsar: name, status, started: new Date(time).toISOString() });

  it("needs a session", async () => {
    expect((await request("/api/pulses/history")).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });

  it("counts the Pulses of the last 12 hours by hour, passed and failed, every hour there", async () => {
    const cookie = await signIn();
    // 12:30: the hours are 01:00 … 12:00, the last one under way.
    const noon = NOW - HOUR / 2;
    fake.setPulses([
      at(noon + 10 * 60_000, "success"),
      at(noon - HOUR + 15 * 60_000, "failure"),
      at(noon - HOUR + 16 * 60_000, "timeout", "shop", "nightly"),
      at(noon - HOUR + 40 * 60_000, "failure"),
      at(noon - HOUR + 45 * 60_000, "success", "shop", "nightly"),
      // Neither counts: skipped during the pause, stopped by the quota of Claude.
      at(noon - 2 * HOUR, "skipped"),
      at(noon - 2 * HOUR + 60_000, "quota"),
      // Before the first hour, and an unreadable start: left out.
      at(noon - 12 * HOUR + 59 * 60_000, "failure"),
      pulse({ id: "bad", status: "failure", started: "yesterday" }),
    ]);

    const response = await request("/api/pulses/history", { cookie });
    expect(response.status).toBe(200);
    const history = (await response.json()) as PulseHistory;
    expect(history).toMatchObject({ range: "12h", step: "1h", bucketMs: HOUR, from: noon - 11 * HOUR });
    expect(history.slots).toHaveLength(12);
    expect(history.slots.map((slot) => slot.at)).toEqual(Array.from({ length: 12 }, (_, index) => noon - (11 - index) * HOUR));
    expect(history.slots[11]).toEqual({ at: noon, succeeded: 1, failed: 0, failing: [] });
    expect(history.slots[10]).toEqual({
      at: noon - HOUR,
      succeeded: 1,
      failed: 3,
      failing: [
        { proto: "atlas", pulsar: "health" },
        { proto: "shop", pulsar: "nightly" },
      ],
    });
    expect(history.slots[9]).toEqual({ at: noon - 2 * HOUR, succeeded: 0, failed: 0, failing: [] });
    expect(history.slots.slice(0, 9).every((slot) => slot.succeeded + slot.failed === 0)).toBe(true);
    // Every Proto, read only.
    expect(fake.calls()).toEqual(["pulse list --json"]);
    expect(((await (await request("/api/activity", { cookie })).json()) as { entries: unknown[] }).entries).toEqual([]);
  });

  it("counts them by half hour over 24 hours for the matrix", async () => {
    const cookie = await signIn();
    fake.setPulses([at(NOW + 60_000, "success"), at(NOW - 60_000, "failure"), at(NOW - 24 * HOUR + 31 * 60_000, "success")]);
    const history = (await (await request("/api/pulses/history?range=24h&step=30m", { cookie })).json()) as PulseHistory;
    expect(history).toMatchObject({ range: "24h", step: "30m", bucketMs: HOUR / 2, from: NOW - 24 * HOUR + HOUR / 2 });
    expect(history.slots).toHaveLength(48);
    expect(history.slots[47]).toMatchObject({ at: NOW, succeeded: 1, failed: 0 });
    expect(history.slots[46]).toMatchObject({ at: NOW - HOUR / 2, succeeded: 0, failed: 1 });
    expect(history.slots[0]).toMatchObject({ at: NOW - 24 * HOUR + HOUR / 2, succeeded: 1 });
  });

  it("refuses an unknown range or step", async () => {
    const cookie = await signIn();
    expect((await request("/api/pulses/history?range=1y", { cookie })).status).toBe(400);
    expect((await request("/api/pulses/history?step=2h", { cookie })).status).toBe(400);
    expect(fake.calls()).toEqual([]);
  });

  it("gives the message of the CLI when it fails", async () => {
    const cookie = await signIn();
    fake.setFailure("nebula: cannot read the reports of the Pulses");
    const response = await request("/api/pulses/history", { cookie });
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "nebula: cannot read the reports of the Pulses" });
  });
});
