import { mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { type ActivityStore, openActivityStore } from "../server/activity.ts";
import { type GuestsSyncOptions, runGuestsSync } from "../server/guests-runner.ts";
import type { GuestsState } from "../shared/guests.ts";
import { FakeCloudflare, OWNER } from "./fake-cloudflare.ts";

const NOW = Date.parse("2026-10-04T12:00:00Z");
const HOUR = 60 * 60 * 1000;
const ALICE = "alice@client.example";

let directory: string;
let activity: ActivityStore;
let cloudflare: FakeCloudflare;
let alerts: number;
let alertFails: boolean;
let now: number;
let previews: Map<string, string[]>;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-guests-"));
  activity = openActivityStore(join(directory, "activity.db"));
  cloudflare = new FakeCloudflare();
  alerts = 0;
  alertFails = false;
  now = NOW;
  previews = new Map([["shop", ["shop.example.com"]]]);
});

afterEach(() => {
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

const guestsFile = () => join(directory, "guests.json");

function writeState(state: GuestsState) {
  writeFileSync(guestsFile(), JSON.stringify(state));
}

function options(overrides: Partial<GuestsSyncOptions> = {}): GuestsSyncOptions {
  return {
    api: cloudflare,
    guestsFile: guestsFile(),
    statusFile: join(directory, "guests-sync.json"),
    settings: {
      domain: "example.com",
      ownerEmail: OWNER,
      ownerPolicy: "Nebula owner",
      guestsEnrollmentPolicy: "Nebula guests, MFA enrollment",
      guestsPlaceholder: "nobody@nebula.invalid",
      sessionDuration: "24h",
      mfa: { allowedAuthenticators: ["totp"], sessionDuration: "24h" },
    },
    readPreviews: async () => previews,
    activity,
    alert: async () => {
      alerts += 1;
      if (alertFails) throw new Error("systemctl: access denied");
    },
    now: () => now,
    log: () => {},
    ...overrides,
  };
}

const entries = () => activity.list(now).map(({ id, ...entry }) => entry);

describe("a run of the sync of the Guests", () => {
  it("does nothing but read without a state file, as before the first Guest", async () => {
    expect(await runGuestsSync(options())).toBe(true);
    expect(cloudflare.writes()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("syncs the Guests of the state file", async () => {
    writeState({ guests: [{ email: ALICE, protos: ["shop"], expiresAt: null }], protos: {} });
    expect(await runGuestsSync(options())).toBe(true);
    expect(cloudflare.emails("Nebula Proto guests: shop")).toEqual([ALICE]);
  });

  it("writes the end of the access of a Guest in Activity, once", async () => {
    writeState({ guests: [{ email: ALICE, protos: ["shop"], expiresAt: new Date(NOW + HOUR).toISOString() }], protos: {} });
    await runGuestsSync(options());
    cloudflare.login(ALICE, "Nebula Proto: shop");
    now = NOW + HOUR;
    await runGuestsSync(options());
    await runGuestsSync(options());
    expect(entries()).toEqual([
      { at: NOW + HOUR, action: "guest-expire", proto: null, service: null, guest: ALICE, origin: "observatory", result: "succeeded", error: null },
    ]);
  });

  it("alerts the phone and writes Activity when it fails, then again a day later while it still fails", async () => {
    writeState({ guests: [{ email: ALICE, protos: ["shop"], expiresAt: null }], protos: {} });
    cloudflare.failing = () => true;

    expect(await runGuestsSync(options())).toBe(false);
    expect(alerts).toBe(1);
    expect(entries()).toEqual([
      {
        at: NOW,
        action: "guests-sync",
        proto: null,
        service: null,
        origin: "observatory",
        result: "failed",
        error: "GET access/apps?per_page=1000: HTTP 500, 10000 internal error",
      },
    ]);

    // Every few minutes, the same failure: neither a new alert nor a new entry.
    now = NOW + HOUR;
    await runGuestsSync(options());
    expect(alerts).toBe(1);
    expect(entries()).toHaveLength(1);

    now = NOW + 24 * HOUR;
    await runGuestsSync(options());
    expect(alerts).toBe(2);

    // Back to normal, a new failure alerts at once.
    cloudflare.failing = null;
    now += HOUR;
    expect(await runGuestsSync(options())).toBe(true);
    cloudflare.failing = () => true;
    now += HOUR;
    await runGuestsSync(options());
    expect(alerts).toBe(3);
    expect(entries()).toHaveLength(2);
  });

  it("alerts again at the next run when the alert itself could not start", async () => {
    cloudflare.failing = () => true;
    alertFails = true;
    await runGuestsSync(options());
    alertFails = false;
    now += 5 * 60 * 1000;
    await runGuestsSync(options());
    expect(alerts).toBe(2);
    expect(entries()).toHaveLength(1);
  });

  it("fails on a state file it cannot read, rather than cutting every Guest", async () => {
    writeState({ guests: [{ email: ALICE, protos: ["shop"], expiresAt: null }], protos: {} });
    await runGuestsSync(options());
    writeFileSync(guestsFile(), "{ not json");
    expect(await runGuestsSync(options())).toBe(false);
    expect(cloudflare.emails("Nebula Proto guests: shop")).toEqual([ALICE]);
    writeFileSync(guestsFile(), JSON.stringify({ guests: [{ email: ALICE, protos: "shop" }], protos: {} }));
    expect(await runGuestsSync(options())).toBe(false);
    expect(entries()[0]!.error).toContain("guests.json");
  });

  it("fails when the Previews cannot be read, rather than deleting every application", async () => {
    writeState({ guests: [{ email: ALICE, protos: ["shop"], expiresAt: null }], protos: {} });
    await runGuestsSync(options());
    const result = await runGuestsSync(
      options({
        readPreviews: async () => {
          throw new Error("nebula proto list --json failed");
        },
      }),
    );
    expect(result).toBe(false);
    expect(cloudflare.appsNamed("Nebula Proto: ")).toHaveLength(1);
  });

  it("runs again when the state file changed during the run", async () => {
    writeState({ guests: [{ email: ALICE, protos: ["shop"], expiresAt: null }], protos: {} });
    let reads = 0;
    await runGuestsSync(
      options({
        readPreviews: async () => {
          reads += 1;
          // The Guest is removed while the first pass runs.
          if (reads === 1) writeState({ guests: [], protos: {} });
          return previews;
        },
      }),
    );
    expect(reads).toBe(2);
    expect(cloudflare.appsNamed("Nebula Proto: ")).toEqual([]);
  });

  it("keeps the revocations left to do in its status file, readable by its owner only", async () => {
    writeState({ guests: [{ email: ALICE, protos: ["shop"], expiresAt: null }], protos: {} });
    await runGuestsSync(options());
    cloudflare.login(ALICE, "Nebula Proto: shop");
    cloudflare.failing = (call) => call.path.startsWith("organizations/");
    writeState({ guests: [], protos: {} });
    await runGuestsSync(options());
    const status = JSON.parse(readFileSync(join(directory, "guests-sync.json"), "utf8")) as { pending: unknown };
    expect(status.pending).toEqual([{ email: ALICE, expired: false }]);
    expect(statSync(join(directory, "guests-sync.json")).mode & 0o777).toBe(0o600);
    cloudflare.failing = null;
    await runGuestsSync(options());
    expect(cloudflare.users.some((user) => user.email === ALICE)).toBe(false);
  });
});
