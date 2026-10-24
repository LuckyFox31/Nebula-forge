import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import type { DiskUse } from "../shared/docker.ts";
import { cleaned, estimate, installFakeNebula, volume } from "./fake-nebula.ts";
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
/** The disk of the server the app reads, before and after a clean; reading it fails while null. */
let disk: DiskUse | null;
let clock: number;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-disk-"));
  savedEnv = { ...process.env };
  fake = installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
  disk = { used: 112_000_000_000, total: 240_000_000_000 };
  clock = Date.parse("2026-10-23T21:43:00Z");
  app = createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: "https://code.example.com",
    metrics: noMetrics,
    now: () => clock,
    disk: async () => {
      if (disk === null) throw new Error("statfs failed");
      return disk;
    },
  });
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

type Session = { cookie: string; csrf: string };

function request(path: string, init: { method?: string; cookie?: string; csrf?: string; body?: unknown } = {}) {
  const headers = new Headers({ Host: HOST });
  if (init.cookie) headers.set("Cookie", init.cookie);
  if (init.csrf) headers.set("X-CSRF-Token", init.csrf);
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  return app.request(`https://${HOST}${path}`, {
    method: init.method ?? "GET",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
}

async function signIn(): Promise<Session> {
  const response = await request("/api/login", { method: "POST", body: { password: vector.password } });
  expect(response.status).toBe(200);
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

function post(session: Session, path: string, body?: unknown) {
  return request(path, { method: "POST", ...session, body });
}

async function entries(session: Session) {
  const response = await request("/api/activity", { cookie: session.cookie });
  return ((await response.json()) as { entries: ActivityEntry[] }).entries;
}

describe("cleaning Docker", () => {
  it("gives the space a clean would free, from nebula docker clean --dry-run, and the disk now, without writing in Activity", async () => {
    const session = await signIn();
    const response = await request("/api/docker/clean", { cookie: session.cookie });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ estimate: estimate(), disk: { used: 112_000_000_000, total: 240_000_000_000 }, cleans: [] });
    expect(fake.calls()).toEqual(["docker clean --dry-run"]);
    expect(await entries(session)).toEqual([]);
  });

  it("still gives the estimate when the disk cannot be read", async () => {
    const session = await signIn();
    disk = null;
    const response = await request("/api/docker/clean", { cookie: session.cookie });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ estimate: estimate(), disk: null });
  });

  it("needs a session to read the estimate", async () => {
    expect((await request("/api/docker/clean")).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });

  it("fails clearly when the CLI prints no JSON", async () => {
    const session = await signIn();
    fake.setEstimate("usage: nebula [-h]");
    const response = await request("/api/docker/clean", { cookie: session.cookie });
    expect(response.status).toBe(502);
    expect(((await response.json()) as { error: string }).error).toMatch(/printed no JSON/);
  });

  it("needs a session and its CSRF token to clean", async () => {
    const session = await signIn();
    expect((await request("/api/docker/clean", { method: "POST" })).status).toBe(401);
    expect((await request("/api/docker/clean", { method: "POST", cookie: session.cookie })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });

  it("runs nebula docker clean, writes the bytes it freed in Activity, and gives the disk after", async () => {
    const session = await signIn();
    // What Docker freed shows on the disk once the clean ran.
    fake.setDelay(0.05);
    const pending = post(session, "/api/docker/clean");
    disk = { used: 109_987_987_500, total: 240_000_000_000 };
    const response = await pending;
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "docker-clean", proto: null, service: null, result: "succeeded", error: null, freed: 2_012_012_500 },
      freed: 2_012_012_500,
      disk: { used: 109_987_987_500, total: 240_000_000_000 },
    });
    expect(fake.calls()).toEqual(["docker clean --json"]);
    expect(await entries(session)).toMatchObject([{ action: "docker-clean", result: "succeeded", freed: 2_012_012_500 }]);
  });

  it("lists the last cleans that succeeded, newest first, with the bytes each freed", async () => {
    const session = await signIn();
    for (const freed of [900_000_000, 4_800_000_000, 2_100_000_000, 5_300_000_000]) {
      fake.setCleaned(cleaned({ freed }));
      expect((await post(session, "/api/docker/clean")).status).toBe(200);
      clock += 60_000;
    }
    fake.setFailure("could not remove the stopped containers: Cannot connect to the Docker daemon");
    expect((await post(session, "/api/docker/clean")).status).toBe(502);
    fake.setFailure("");
    // An entry of a journal of before the column: a clean with no bytes.
    activity.record({ at: clock - 10 * 24 * 60 * 60 * 1000, action: "docker-clean", proto: null, service: null, result: "succeeded", error: null });
    const { cleans } = (await (await request("/api/docker/clean", { cookie: session.cookie })).json()) as { cleans: ActivityEntry[] };
    expect(cleans.map((entry) => entry.freed)).toEqual([5_300_000_000, 2_100_000_000, 4_800_000_000]);
    expect(cleans.every((entry) => entry.result === "succeeded")).toBe(true);
  });

  it("fails clearly when the clean prints no JSON, and writes the failure in Activity", async () => {
    const session = await signIn();
    fake.setCleaned("Removed the images no container uses");
    const response = await post(session, "/api/docker/clean");
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: expect.stringMatching(/printed no JSON/), entry: { action: "docker-clean", result: "failed" } });
    expect((await entries(session))[0]).not.toHaveProperty("freed");
  });

  it("gives the message of the CLI as is when the clean fails, and writes the failure in Activity", async () => {
    const session = await signIn();
    fake.setFailure("could not remove the stopped containers: Cannot connect to the Docker daemon");
    const response = await post(session, "/api/docker/clean");
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      error: "could not remove the stopped containers: Cannot connect to the Docker daemon",
      entry: { action: "docker-clean", result: "failed" },
    });
  });

  it("runs one action on the disk of Docker at a time", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const [clean, deletion] = await Promise.all([
      post(session, "/api/docker/clean"),
      post(session, "/api/volumes/shop_db/delete", { confirm: "shop_db" }),
    ]);
    expect(clean.status).toBe(200);
    expect(deletion.status).toBe(409);
    expect(fake.calls()).toEqual(["docker clean --json"]);
  });
});

describe("the volumes", () => {
  it("lists them from nebula volume list --json, without writing in Activity", async () => {
    const session = await signIn();
    const volumes = [volume(), volume({ name: "old_db", proto: "old", status: "orphan", containers: [] })];
    fake.setVolumes(volumes);
    const response = await request("/api/volumes", { cookie: session.cookie });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ volumes });
    expect(fake.calls()).toEqual(["volume list --json"]);
    expect(await entries(session)).toEqual([]);
  });

  it("deletes one once its name is typed again, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await post(session, "/api/volumes/old_db/delete", { confirm: "old_db" });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "volume-delete", proto: null, service: null, volumes: ["old_db"], result: "succeeded" },
    });
    // After "--": whatever the name, the CLI reads it as a volume, never as an option.
    expect(fake.calls()).toEqual(["volume delete -- old_db"]);
    expect(await entries(session)).toMatchObject([{ action: "volume-delete", volumes: ["old_db"] }]);
  });

  it("needs the exact name of the volume to delete it", async () => {
    const session = await signIn();
    for (const confirm of ["old", "old_db ", "", undefined, 1]) {
      const response = await post(session, "/api/volumes/old_db/delete", { confirm });
      expect(response.status).toBe(400);
      expect(await response.json()).toEqual({ error: "Type the name of the volume, old_db, to delete it." });
    }
    expect((await request("/api/volumes/old_db/delete", { method: "POST", cookie: session.cookie, body: { confirm: "old_db" } })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
    expect(await entries(session)).toEqual([]);
  });

  it("gives the refusal of the CLI for a volume a running container uses, and writes it in Activity", async () => {
    const session = await signIn();
    const message = "shop_db is used by the running container shop-db-1: stop shop first: nebula proto stop shop, then delete it";
    fake.setFailure(message);
    const response = await post(session, "/api/volumes/shop_db/delete", { confirm: "shop_db" });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      error: message,
      entry: { action: "volume-delete", volumes: ["shop_db"], result: "failed", error: message },
    });
  });

  it("purges the orphans it was shown, and writes them in Activity", async () => {
    const session = await signIn();
    const response = await post(session, "/api/volumes/prune", { volumes: ["old_db", "scratch"] });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "volume-prune", proto: null, volumes: ["old_db", "scratch"], result: "succeeded" },
    });
    // The CLI checks that each is still an orphan: it deletes none otherwise.
    expect(fake.calls()).toEqual(["volume prune -- old_db scratch"]);
  });

  it("needs the list of the orphans shown to purge them", async () => {
    const session = await signIn();
    for (const body of [{}, { volumes: [] }, { volumes: "old_db" }, { volumes: ["old_db", 3] }, { volumes: [""] }, null]) {
      const response = await post(session, "/api/volumes/prune", body);
      expect(response.status).toBe(400);
      expect(await response.json()).toEqual({ error: "Give the orphan volumes to purge." });
    }
    expect(fake.calls()).toEqual([]);
  });

  it("gives the refusal of the CLI when a volume shown is no longer an orphan", async () => {
    const session = await signIn();
    fake.setFailure("blog_cache is not an orphan: nothing was deleted, see nebula volume list");
    const response = await post(session, "/api/volumes/prune", { volumes: ["blog_cache"] });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ entry: { action: "volume-prune", result: "failed" } });
  });
});

describe("the journal of an earlier Observatory", () => {
  it("gains the volumes of the actions, and keeps its entries", () => {
    const path = join(directory, "earlier.db");
    const db = new DatabaseSync(path);
    db.exec(`CREATE TABLE activity (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, action TEXT NOT NULL,
      proto TEXT, service TEXT, result TEXT NOT NULL, error TEXT)`);
    db.prepare("INSERT INTO activity (at, action, proto, service, result, error) VALUES (?, 'stop', 'shop', NULL, 'succeeded', NULL)").run(1000);
    db.close();
    const earlier = openActivityStore(path);
    earlier.record({ at: 2000, action: "volume-prune", proto: null, service: null, volumes: ["old_db"], result: "succeeded", error: null });
    expect(earlier.list(3000)).toEqual([
      { id: 2, at: 2000, action: "volume-prune", proto: null, service: null, volumes: ["old_db"], origin: "observatory", result: "succeeded", error: null },
      // Written before the origin was: the Observatory, the only one that wrote then.
      { id: 1, at: 1000, action: "stop", proto: "shop", service: null, origin: "observatory", result: "succeeded", error: null },
    ]);
    earlier.close();
  });
});
