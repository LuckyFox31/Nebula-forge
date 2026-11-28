import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { type ActivityStore, openActivityStore } from "../server/activity.ts";
import { createApp } from "../server/app.ts";
import { readRecoveryKit } from "../server/recovery-kit.ts";
import { readAvailable, readBaseParts, readVersion } from "../server/version.ts";
import { openStore, type Store } from "../server/store.ts";
import type { Account } from "../shared/account.ts";
import { installFakeNebula } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The account of the owner, for the page Account and the sidebar: the email of the owner, served to a
// signed-in Device only, and null where the Guests, which know it, are not set up. With it, the installed version of
// Nebula, read from /etc/nebula/version at each request (ADR 0040).

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const OWNER = "owner@example.com";

let directory: string;
let store: Store;
let activity: ActivityStore;
let savedEnv: NodeJS.ProcessEnv;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-account-api-"));
  savedEnv = { ...process.env };
  installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

function app(withGuests = true, version?: () => string | null) {
  return createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: "https://code.example.com",
    metrics: noMetrics,
    guests: withGuests ? { file: join(directory, "guests.json"), ownerEmail: OWNER, startSync: async () => {} } : undefined,
    version,
  });
}

async function signIn(observatory: ReturnType<typeof app>): Promise<string> {
  const response = await observatory.request("/api/login", {
    method: "POST",
    headers: { Host: HOST, "Content-Type": "application/json" },
    body: JSON.stringify({ password: vector.password }),
  });
  expect(response.status).toBe(200);
  return (response.headers.get("Set-Cookie") ?? "").split(";")[0]!;
}

describe("the account of the owner", () => {
  it("serves the email of the owner to a signed-in Device", async () => {
    const observatory = app();
    const cookie = await signIn(observatory);
    const response = await observatory.request("/api/account", { headers: { Host: HOST, Cookie: cookie } });
    expect(response.status).toBe(200);
    expect((await response.json()) as Account).toEqual({ email: OWNER, version: null, available: null, recoveryKit: null, base: null });
  });

  it("refuses a Device without a session", async () => {
    const response = await app().request("/api/account", { headers: { Host: HOST } });
    expect(response.status).toBe(401);
    expect(JSON.stringify(await response.json())).not.toContain(OWNER);
  });

  it("refuses a Device whose session has ended", async () => {
    const observatory = app();
    const cookie = await signIn(observatory);
    const csrf = ((await (await observatory.request("/api/session", { headers: { Host: HOST, Cookie: cookie } })).json()) as { csrfToken: string })
      .csrfToken;
    const logout = await observatory.request("/api/logout", {
      method: "POST",
      headers: { Host: HOST, Cookie: cookie, "X-CSRF-Token": csrf, Origin: `https://${HOST}` },
    });
    expect(logout.status).toBe(204);
    expect((await observatory.request("/api/account", { headers: { Host: HOST, Cookie: cookie } })).status).toBe(401);
  });

  it("gives no email where the Guests are not set up", async () => {
    const observatory = app(false);
    const cookie = await signIn(observatory);
    const response = await observatory.request("/api/account", { headers: { Host: HOST, Cookie: cookie } });
    expect((await response.json()) as Account).toEqual({ email: null, version: null, available: null, recoveryKit: null, base: null });
  });

  it("gives the installed version of Nebula, read again at each request", async () => {
    const file = join(directory, "version");
    writeFileSync(file, "1.2.0\n");
    const observatory = app(true, () => readVersion(file));
    const cookie = await signIn(observatory);
    const read = async () =>
      ((await (await observatory.request("/api/account", { headers: { Host: HOST, Cookie: cookie } })).json()) as Account).version;
    expect(await read()).toBe("1.2.0");
    writeFileSync(file, "1.3.0-rc.1\n");
    expect(await read()).toBe("1.3.0-rc.1");
    rmSync(file);
    expect(await read()).toBeNull();
  });

  it("gives the version sudo nebula update would propose, as the Forge noted it, read again at each request", async () => {
    const versionFile = join(directory, "version");
    const statusFile = join(directory, "forge-status.json");
    writeFileSync(versionFile, "1.2.0\n");
    const status = (available: unknown, extra: object = {}) =>
      writeFileSync(statusFile, JSON.stringify({ forge_status: 1, version: "1.2.0", update: { checked_at: "2026-11-28T03:00:00Z", available, error: null }, ...extra }));
    const observatory = createApp({
      store,
      activity,
      passwordDigest: vector.digest,
      remoteAddress: () => "172.18.0.2",
      codeServerUrl: "https://code.example.com",
      metrics: noMetrics,
      version: () => readVersion(versionFile),
      available: (installed) => readAvailable(statusFile, installed),
    });
    const cookie = await signIn(observatory);
    const read = async () =>
      ((await (await observatory.request("/api/account", { headers: { Host: HOST, Cookie: cookie } })).json()) as Account).available;
    expect(await read()).toBeNull();
    // The address of the notes is always that of Nebula, whatever the file says.
    status({ version: "2.0.0", major: true, prerelease: false, url: "https://elsewhere.example/notes" });
    expect(await read()).toEqual({
      version: "2.0.0",
      major: true,
      prerelease: false,
      url: "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v2.0.0",
      checkedAt: "2026-11-28T03:00:00Z",
    });
    status(null);
    expect(await read()).toBeNull();
    // The version installed meanwhile, by sudo nebula update, is no new version.
    status({ version: "1.3.0", major: false, prerelease: false });
    writeFileSync(versionFile, "1.3.0\n");
    expect(await read()).toBeNull();
    for (const broken of ["{", JSON.stringify({ forge_status: 2, update: { available: { version: "1.4.0" } } }), JSON.stringify({ forge_status: 1, update: { available: { version: "1.4; rm" } } })]) {
      writeFileSync(statusFile, broken);
      expect(await read()).toBeNull();
    }
  });

  it("says whether the backups and the alerts are set up, as the Forge noted it, read again at each request", async () => {
    const statusFile = join(directory, "forge-status.json");
    const observatory = createApp({
      store,
      activity,
      passwordDigest: vector.digest,
      remoteAddress: () => "172.18.0.2",
      codeServerUrl: "https://code.example.com",
      metrics: noMetrics,
      base: () => readBaseParts(statusFile),
    });
    const cookie = await signIn(observatory);
    const read = async () => ((await (await observatory.request("/api/account", { headers: { Host: HOST, Cookie: cookie } })).json()) as Account).base;
    // An installation of before the Forge has no status: nothing to remind.
    expect(await read()).toBeNull();
    writeFileSync(statusFile, JSON.stringify({ forge_status: 1, version: "1.0.0", backups: { configured: false }, alerts: { configured: true } }));
    expect(await read()).toEqual({ backups: false, alerts: true });
    // sudo nebula configure backups, without restarting the Observatory.
    writeFileSync(statusFile, JSON.stringify({ forge_status: 1, version: "1.0.0", backups: { configured: true }, alerts: { configured: true } }));
    expect(await read()).toEqual({ backups: true, alerts: true });
    for (const broken of [
      "{",
      JSON.stringify({ forge_status: 2, backups: { configured: false }, alerts: { configured: false } }),
      JSON.stringify({ forge_status: 1, backups: { configured: "no" }, alerts: { configured: false } }),
      JSON.stringify({ forge_status: 1, backups: { configured: false } }),
    ]) {
      writeFileSync(statusFile, broken);
      expect(await read()).toBeNull();
    }
  });

  it("says whether the Recovery Kit holds the configuration as it is, read again at each request", async () => {
    const statusFile = join(directory, "forge-status.json");
    const status = (fields: object) => writeFileSync(statusFile, JSON.stringify({ forge_status: 1, version: "1.2.0", ...fields }));
    const observatory = createApp({
      store,
      activity,
      passwordDigest: vector.digest,
      remoteAddress: () => "172.18.0.2",
      codeServerUrl: "https://code.example.com",
      metrics: noMetrics,
      recoveryKit: () => readRecoveryKit(statusFile),
    });
    const cookie = await signIn(observatory);
    const read = async () =>
      ((await (await observatory.request("/api/account", { headers: { Host: HOST, Cookie: cookie } })).json()) as Account).recoveryKit;
    // No status, or one that does not say when the configuration changed: nothing is known.
    expect(await read()).toBeNull();
    status({});
    expect(await read()).toBeNull();
    // Never exported.
    status({ config_changed_at: "2026-11-28T10:00:00Z" });
    expect(await read()).toEqual({ configChangedAt: "2026-11-28T10:00:00Z", exportedAt: null, stale: true });
    // Exported from the configuration as it is.
    const kit = { exported_at: "2026-11-28T10:05:00Z", config_changed_at: "2026-11-28T10:00:00Z" };
    status({ config_changed_at: "2026-11-28T10:00:00Z", recovery_kit: kit });
    expect(await read()).toEqual({ configChangedAt: "2026-11-28T10:00:00Z", exportedAt: "2026-11-28T10:05:00Z", stale: false });
    // The configuration changed since, by sudo nebula configure.
    status({ config_changed_at: "2026-11-28T11:00:00Z", recovery_kit: kit });
    expect(await read()).toEqual({ configChangedAt: "2026-11-28T11:00:00Z", exportedAt: "2026-11-28T10:05:00Z", stale: true });
    for (const broken of ["{", JSON.stringify({ forge_status: 2, config_changed_at: "2026-11-28T10:00:00Z" }), JSON.stringify({ forge_status: 1, config_changed_at: "yesterday" })]) {
      writeFileSync(statusFile, broken);
      expect(await read()).toBeNull();
    }
  });

  it("offers no route that updates Nebula", async () => {
    const observatory = app();
    const cookie = await signIn(observatory);
    const csrf = ((await (await observatory.request("/api/session", { headers: { Host: HOST, Cookie: cookie } })).json()) as { csrfToken: string })
      .csrfToken;
    for (const path of ["/api/update", "/api/account/update", "/api/nebula/update"]) {
      const response = await observatory.request(path, {
        method: "POST",
        headers: { Host: HOST, Cookie: cookie, "X-CSRF-Token": csrf, Origin: `https://${HOST}` },
      });
      expect(response.status).toBe(404);
    }
  });
});
