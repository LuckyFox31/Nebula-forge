import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import { installFakeNebula, pulsar, pulse, report } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";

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
