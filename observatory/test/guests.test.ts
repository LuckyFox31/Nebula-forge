import { createHash } from "node:crypto";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { type ActivityStore, openActivityStore } from "../server/activity.ts";
import { createApp } from "../server/app.ts";
import { digestOf, expiryOf, updateGuests } from "../server/guests.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import type { GuestsState, GuestsView } from "../shared/guests.ts";
import { installFakeNebula, proto } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The Guests from the Observatory (ADR 0020): each action checks what it is given, writes the state
// file, starts the sync and is written in Activity. Cloudflare is never reached from here.

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const OWNER = "owner@example.com";
const ALICE = "alice@client.example";
const BOB = "bob@friend.example";
const TIMEZONE = "Europe/Paris";
// Sunday 4 October 2026, 14:00 in Paris.
const NOW = Date.parse("2026-10-04T12:00:00Z");
const HOUR = 60 * 60 * 1000;
const DAY = 24 * HOUR;

let directory: string;
let store: Store;
let activity: ActivityStore;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;
let syncs: number;
let syncFails: boolean;
let session: { cookie: string; csrf: string };
let fake: ReturnType<typeof installFakeNebula>;

const guestsFile = () => join(directory, "config", "guests.json");

beforeEach(async () => {
  directory = mkdtempSync(join(tmpdir(), "observatory-guests-api-"));
  savedEnv = { ...process.env };
  fake = installFakeNebula(directory);
  process.env.FAKE_NEBULA_GUESTS = guestsFile();
  fake.setProtos([proto(), proto({ name: "blog", previews: [] }), proto({ name: "atlas" })]);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
  syncs = 0;
  syncFails = false;
  app = createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    now: () => NOW,
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: "https://code.example.com",
    metrics: noMetrics,
    timezone: TIMEZONE,
    guests: {
      file: guestsFile(),
      ownerEmail: OWNER,
      async startSync() {
        syncs++;
        if (syncFails) throw new Error("Failed to start nebula-guests-sync.service");
      },
    },
  });
  const response = await request("/api/login", { method: "POST", body: { password: vector.password } });
  session = {
    cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!,
    csrf: ((await response.json()) as { csrfToken: string }).csrfToken,
  };
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

function request(path: string, init: { method?: string; body?: unknown } = {}) {
  const headers = new Headers({ Host: HOST });
  if (session) {
    headers.set("Cookie", session.cookie);
    headers.set("X-CSRF-Token", session.csrf);
  }
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  return app.request(`https://${HOST}${path}`, {
    method: init.method ?? "GET",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
}

const post = (path: string, body?: unknown) => request(path, { method: "POST", body });
const invite = (body: unknown) => post("/api/guests", body);
const state = () => JSON.parse(readFileSync(guestsFile(), "utf8")) as GuestsState;
const entries = () => activity.list(NOW);

function writeState(value: GuestsState) {
  mkdirSync(dirname(guestsFile()), { recursive: true });
  writeFileSync(guestsFile(), JSON.stringify(value));
}

async function inviteAlice() {
  const response = await invite({ email: ALICE, protos: ["shop"], length: { duration: "1w" } });
  expect(response.status, await response.clone().text()).toBe(200);
}

describe("the list of the Guests", () => {
  it("is empty before the first one, with the email of the owner", async () => {
    const response = await request("/api/guests");
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ guests: [], protos: {}, ownerEmail: OWNER });
  });

  it("is that of the state file", async () => {
    await inviteAlice();
    const view = (await (await request("/api/guests")).json()) as GuestsView;
    expect(view.guests).toEqual([{ email: ALICE, protos: ["shop"], expiresAt: new Date(NOW + 7 * DAY).toISOString() }]);
  });

  it("needs a session", async () => {
    session = undefined as unknown as typeof session;
    expect((await request("/api/guests")).status).toBe(401);
  });
});

describe("inviting a Guest", () => {
  it("writes it in the state file through the CLI, starts the sync and writes it in Activity", async () => {
    const response = await invite({ email: "  Alice@Client.Example ", protos: ["shop", "blog", "shop"], length: { duration: "24h" } });
    expect(response.status).toBe(200);
    expect(state()).toEqual({
      guests: [{ email: ALICE, protos: ["blog", "shop"], expiresAt: new Date(NOW + DAY).toISOString() }],
      protos: {},
    });
    // nebula guests write, over no file yet: the CLI writes it under its lock, readable by dev only.
    expect(fake.calls()).toContain("guests write --expect=none");
    expect(syncs).toBe(1);
    const body = (await response.json()) as { entry: ActivityEntry; guests: GuestsView };
    expect(body.guests.guests).toHaveLength(1);
    expect(entries()).toEqual([
      expect.objectContaining({ action: "guest-invite", guest: ALICE, protos: ["blog", "shop"], proto: null, result: "succeeded" }),
    ]);
  });

  it.each([
    ["48h", NOW + 2 * DAY],
    ["1w", NOW + 7 * DAY],
    // 4 November at 14:00 in Paris, in winter time: 13:00 UTC.
    ["1m", Date.parse("2026-11-04T13:00:00Z")],
    ["3m", Date.parse("2027-01-04T13:00:00Z")],
  ])("for %s, from now", async (duration, end) => {
    await invite({ email: ALICE, protos: ["shop"], length: { duration } });
    expect(state().guests[0]!.expiresAt).toBe(new Date(end).toISOString());
  });

  it("for good", async () => {
    await invite({ email: ALICE, protos: ["shop"], length: { duration: "permanent" } });
    expect(state().guests[0]!.expiresAt).toBeNull();
  });

  it("until a date and a time of the time zone of Nebula", async () => {
    await invite({ email: ALICE, protos: ["shop"], length: { until: "2026-10-12T18:30" } });
    expect(state().guests[0]!.expiresAt).toBe("2026-10-12T16:30:00.000Z");
  });

  it("keeps the other Guests and the settings of the Protos", async () => {
    writeState({ guests: [{ email: BOB, protos: ["blog"], expiresAt: null }], protos: { shop: { requireMfa: true } } });
    const digest = createHash("sha256").update(readFileSync(guestsFile())).digest("hex");
    await inviteAlice();
    expect(fake.calls()).toContain(`guests write --expect=${digest}`);
    expect(state().guests.map((guest) => guest.email)).toEqual([BOB, ALICE]);
    expect(state().protos).toEqual({ shop: { requireMfa: true } });
  });

  it.each([
    [{ email: "not-an-email", protos: ["shop"], length: { duration: "1w" } }, "email", /not an email address/],
    [{ email: "OWNER@example.com", protos: ["shop"], length: { duration: "1w" } }, "email", /email of the owner/],
    [{ email: ALICE, protos: ["shop", "ghost"], length: { duration: "1w" } }, "protos", /No Proto named ghost/],
    [{ email: ALICE, protos: [], length: { duration: "1w" } }, "protos", /at least one Proto/],
    [{ email: ALICE, protos: ["shop"], length: { duration: "2y" } }, "length", /how long the access runs/],
    [{ email: ALICE, protos: ["shop"], length: { until: "2026-10-04T13:00" } }, "length", /has passed/],
    [{ email: ALICE, protos: ["shop"], length: { until: "2026-02-30T10:00" } }, "length", /no date and time/],
    [{ email: ALICE, protos: ["shop"], length: { until: "2027-03-28T02:30" } }, "length", /clocks skip it/],
  ])("refuses %j, on its field, and writes the refusal in Activity", async (body, field, message) => {
    const response = await invite(body);
    expect(response.status).toBe(400);
    const answer = (await response.json()) as { error: string; field: string; entry: ActivityEntry };
    expect(answer.error).toMatch(message);
    expect(answer.field).toBe(field);
    expect(answer.entry).toMatchObject({ action: "guest-invite", result: "failed" });
    expect(syncs).toBe(0);
    expect(() => statSync(guestsFile())).toThrow();
  });

  it("refuses an email that is a Guest already", async () => {
    await inviteAlice();
    const response = await invite({ email: ALICE.toUpperCase(), protos: ["blog"], length: { duration: "1w" } });
    expect(response.status).toBe(400);
    expect(((await response.json()) as { error: string }).error).toMatch(/a Guest already/);
    expect(state().guests).toHaveLength(1);
  });

  it("refuses a form that lacks a value, without writing it in Activity", async () => {
    for (const body of [{}, { email: ALICE, protos: "shop", length: { duration: "1w" } }, { email: ALICE, protos: ["shop"] }]) {
      expect((await invite(body)).status).toBe(400);
    }
    expect(entries()).toEqual([]);
  });

  it("succeeds when the sync cannot start: its timer runs it within minutes", async () => {
    syncFails = true;
    await inviteAlice();
    expect(state().guests).toHaveLength(1);
    expect(entries()[0]).toMatchObject({ result: "succeeded" });
  });

  it("refuses a state file it cannot read, rather than replace it", async () => {
    writeState({ guests: "nope" } as unknown as GuestsState);
    const response = await invite({ email: ALICE, protos: ["shop"], length: { duration: "1w" } });
    expect(response.status).toBe(500);
    expect(readFileSync(guestsFile(), "utf8")).toBe('{"guests":"nope"}');
  });
});

describe("extending an access", () => {
  it("counts from now, written in Activity", async () => {
    writeState({ guests: [{ email: ALICE, protos: ["shop"], expiresAt: new Date(NOW - DAY).toISOString() }], protos: {} });
    const response = await post(`/api/guests/${encodeURIComponent(ALICE)}/extend`, { length: { duration: "48h" } });
    expect(response.status).toBe(200);
    expect(state().guests[0]!.expiresAt).toBe(new Date(NOW + 2 * DAY).toISOString());
    expect(syncs).toBe(1);
    expect(entries()[0]).toMatchObject({ action: "guest-extend", guest: ALICE, result: "succeeded" });
  });

  it("refuses an email that is no Guest", async () => {
    const response = await post(`/api/guests/${encodeURIComponent(BOB)}/extend`, { length: { duration: "48h" } });
    expect(response.status).toBe(400);
    expect(((await response.json()) as { error: string }).error).toMatch(/not a Guest/);
  });
});

describe("changing the Protos of a Guest", () => {
  it("replaces them, even with none, written in Activity with them", async () => {
    await inviteAlice();
    let response = await post(`/api/guests/${encodeURIComponent(ALICE)}/protos`, { protos: ["atlas", "blog"] });
    expect(response.status).toBe(200);
    expect(state().guests[0]!.protos).toEqual(["atlas", "blog"]);
    response = await post(`/api/guests/${encodeURIComponent(ALICE)}/protos`, { protos: [] });
    expect(response.status).toBe(200);
    expect(state().guests[0]!.protos).toEqual([]);
    expect(entries()[1]).toMatchObject({ action: "guest-protos", guest: ALICE, protos: ["atlas", "blog"] });
    expect(syncs).toBe(3);
  });

  it("refuses a Proto that does not exist", async () => {
    await inviteAlice();
    const response = await post(`/api/guests/${encodeURIComponent(ALICE)}/protos`, { protos: ["ghost"] });
    expect(response.status).toBe(400);
    expect(state().guests[0]!.protos).toEqual(["shop"]);
  });
});

describe("removing a Guest", () => {
  it("takes it out of the state file, written in Activity", async () => {
    writeState({
      guests: [
        { email: ALICE, protos: ["shop"], expiresAt: null },
        { email: BOB, protos: ["blog"], expiresAt: null },
      ],
      protos: {},
    });
    const response = await post(`/api/guests/${encodeURIComponent(ALICE)}/remove`);
    expect(response.status).toBe(200);
    expect(state().guests.map((guest) => guest.email)).toEqual([BOB]);
    expect(syncs).toBe(1);
    expect(entries()[0]).toMatchObject({ action: "guest-remove", guest: ALICE, result: "succeeded" });
  });
});

describe("the setting Require MFA of the Guests of a Proto", () => {
  it("is turned on and off, written in Activity on the Proto", async () => {
    let response = await post("/api/protos/shop/sharing", { requireMfa: true });
    expect(response.status).toBe(200);
    expect(state().protos).toEqual({ shop: { requireMfa: true } });
    response = await post("/api/protos/shop/sharing", { requireMfa: false });
    expect(state().protos).toEqual({ shop: { requireMfa: false } });
    expect(syncs).toBe(2);
    expect(entries().map((entry) => [entry.action, entry.proto])).toEqual([
      ["sharing-mfa-off", "shop"],
      ["sharing-mfa-on", "shop"],
    ]);
  });

  it("refuses a Proto that does not exist", async () => {
    const response = await post("/api/protos/ghost/sharing", { requireMfa: true });
    expect(response.status).toBe(400);
    expect(entries()[0]).toMatchObject({ action: "sharing-mfa-on", proto: "ghost", result: "failed" });
  });
});

describe("writing the state file", () => {
  it("changes again a file the CLI changed since it was read, from what the CLI wrote", async () => {
    writeState({ guests: [{ email: BOB, protos: ["shop"], expiresAt: null }], protos: {} });
    let attempts = 0;
    const state = await updateGuests(
      guestsFile(),
      (current) => void current.guests.push({ email: ALICE, protos: ["blog"], expiresAt: null }),
      async (text, expected) => {
        attempts++;
        if (attempts === 1) {
          // Meanwhile, a deletion of shop took it out of the Guests.
          writeState({ guests: [{ email: BOB, protos: [], expiresAt: null }], protos: {} });
          return false;
        }
        expect(expected).toBe(digestOf(readFileSync(guestsFile(), "utf8")));
        writeFileSync(guestsFile(), text);
        return true;
      },
    );
    expect(attempts).toBe(2);
    expect(state.guests).toEqual([
      { email: BOB, protos: [], expiresAt: null },
      { email: ALICE, protos: ["blog"], expiresAt: null },
    ]);
  });

  it("gives up on a file that keeps changing", async () => {
    await expect(updateGuests(guestsFile(), () => {}, async () => false)).rejects.toThrow(/keeps changing/);
  });
});

describe("the end of an access", () => {
  it("comes after the same day and time of the next month, or the last day of a shorter one", () => {
    const january31 = Date.parse("2027-01-31T09:00:00Z");
    expect(expiryOf({ duration: "1m" }, january31, TIMEZONE)).toBe("2027-02-28T09:00:00.000Z");
  });
});
