import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import { installFakeNebula } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const DAY = 24 * 60 * 60 * 1000;

let directory: string;
let store: Store;
let activity: ActivityStore;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;
let fake: ReturnType<typeof installFakeNebula>;
let clock: number;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-actions-"));
  savedEnv = { ...process.env };
  fake = installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
  clock = Date.UTC(2026, 9, 1, 12);
  app = createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    now: () => clock,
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

function request(path: string, init: { method?: string; cookie?: string; csrf?: string } = {}) {
  const headers = new Headers({ Host: HOST });
  if (init.cookie) headers.set("Cookie", init.cookie);
  if (init.csrf) headers.set("X-CSRF-Token", init.csrf);
  return app.request(`https://${HOST}${path}`, { method: init.method ?? "GET", headers });
}

async function signIn() {
  const response = await app.request(`https://${HOST}/api/login`, {
    method: "POST",
    headers: { Host: HOST, "Content-Type": "application/json" },
    body: JSON.stringify({ password: vector.password }),
  });
  expect(response.status).toBe(200);
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

/** Runs an action as the interface does: POST, with the cookie and the CSRF token of the session. */
async function act(path: string, session: { cookie: string; csrf: string }) {
  return request(`/api/protos/${path}`, { method: "POST", ...session });
}

async function entries(session: { cookie: string }) {
  const response = await request("/api/activity", { cookie: session.cookie });
  expect(response.status).toBe(200);
  return ((await response.json()) as { entries: ActivityEntry[] }).entries;
}

describe("actions on the containers of a Proto", () => {
  it("need a session and its CSRF token", async () => {
    const session = await signIn();
    expect((await request("/api/protos/shop/start", { method: "POST" })).status).toBe(401);
    expect((await request("/api/protos/shop/start", { method: "POST", cookie: session.cookie })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
    expect(await entries(session)).toEqual([]);
  });

  it("start, stop and restart a Proto through the nebula CLI", async () => {
    const session = await signIn();
    for (const action of ["start", "stop", "restart"]) {
      const response = await act(`shop/${action}`, session);
      expect(response.status).toBe(200);
      expect(await response.json()).toMatchObject({
        entry: { action, proto: "shop", service: null, result: "succeeded", error: null },
      });
    }
    // After "--": whatever the name, the CLI reads it as a name, never as an option.
    expect(fake.calls()).toEqual(["proto start --origin=observatory -- shop", "proto stop -- shop", "proto restart --origin=observatory -- shop"]);
  });

  it("restart a single service of a Proto", async () => {
    const session = await signIn();
    const response = await act("shop/services/web/restart", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "restart", proto: "shop", service: "web" } });
    expect(fake.calls()).toEqual(["proto restart --origin=observatory -- shop web"]);
  });

  it("give the refusal of the guard of the compose file as is, a line per refusal, and write it in Activity once", async () => {
    const session = await signIn();
    const refusal = [
      "the compose file of shop is refused: it would give a container root on the server, or reach out of the Proto. Fix each line in the compose file, then try again:",
      "  web: privileged: gives the container root on the server; remove it",
      "  db: volumes: /var/run/docker.sock: mounts /var/run/docker.sock, the socket of Docker: the container would drive Docker, and so be root on the server; remove this mount",
    ].join("\n");
    fake.setFailure(refusal, 5);
    for (const path of ["shop/start", "shop/restart", "shop/services/web/restart"]) {
      const response = await act(path, session);
      expect(response.status).toBe(502);
      expect(await response.json()).toMatchObject({ error: refusal, entry: { proto: "shop", origin: "observatory", result: "failed", error: refusal } });
    }
    expect((await entries(session)).map((entry) => entry.error)).toEqual([refusal, refusal, refusal]);
  });

  it("give the message of the CLI as is when it fails", async () => {
    const session = await signIn();
    fake.setFailure("could not start shop: Error response from daemon: port is already allocated");
    const response = await act("shop/start", session);
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      error: "could not start shop: Error response from daemon: port is already allocated",
      entry: { action: "start", proto: "shop", result: "failed" },
    });
  });

  it("refuse a second action on a Proto while one runs, but not on another Proto", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const [first, second, other] = await Promise.all([
      act("shop/restart", session),
      act("shop/services/web/restart", session),
      act("blog/stop", session),
    ]);
    expect(first.status).toBe(200);
    expect(second.status).toBe(409);
    expect(await second.json()).toEqual({ error: "An action is already running on shop: wait for it to end." });
    expect(other.status).toBe(200);
    expect(fake.calls().sort()).toEqual(["proto restart --origin=observatory -- shop", "proto stop -- blog"]);

    // Once it ended, the Proto takes actions again.
    fake.setDelay(0);
    expect((await act("shop/services/web/restart", session)).status).toBe(200);
  });

  it("are unknown beyond start, stop and restart", async () => {
    const session = await signIn();
    expect((await act("shop/pause", session)).status).toBe(404);
    expect((await act("shop/services/web/stop", session)).status).toBe(404);
    expect(fake.calls()).toEqual([]);
  });
});

describe("Activity", () => {
  it("needs a session", async () => {
    expect((await request("/api/activity")).status).toBe(401);
  });

  it("lists every action, succeeded or failed, newest first", async () => {
    const session = await signIn();
    await act("shop/start", session);
    clock += 60 * 1000;
    fake.setFailure("shop has no service 'api': its services are web");
    await act("shop/services/api/restart", session);

    expect(await entries(session)).toEqual([
      {
        id: expect.any(Number),
        at: clock,
        action: "restart",
        proto: "shop",
        service: "api",
        origin: "observatory",
        result: "failed",
        error: "shop has no service 'api': its services are web",
      },
      {
        id: expect.any(Number),
        at: clock - 60 * 1000,
        action: "start",
        proto: "shop",
        service: null,
        origin: "observatory",
        result: "succeeded",
        error: null,
      },
    ]);
  });

  it("lists the refusals the nebula CLI wrote in it, with their origin", async () => {
    const session = await signIn();
    await act("shop/start", session);
    // As the CLI writes the refusal of its guard asked from a Claude session, in the same journal.
    const message = "the compose file of blog is refused: it would give a container root on the server, or reach out of the Proto. Fix each line in the compose file, then try again:\n  web: privileged: gives the container root on the server; remove it";
    const db = new DatabaseSync(join(directory, "activity.db"));
    db.prepare("INSERT INTO activity (at, action, proto, service, origin, result, error) VALUES (?, ?, ?, ?, ?, 'failed', ?)").run(
      clock + 1000,
      "start",
      "blog",
      null,
      "cli",
      message,
    );
    db.close();

    expect((await entries(session)).map(({ action, proto, origin, error }) => ({ action, proto, origin, error }))).toEqual([
      { action: "start", proto: "blog", origin: "cli", error: message },
      { action: "start", proto: "shop", origin: "observatory", error: null },
    ]);
  });

  it("lists the requests of a Proto to its Docker that the warden refused, with their origin", async () => {
    const session = await signIn();
    // As the warden writes the refusal of a request docker compose sent from a Claude session (ADR 0026).
    const message = "the container blog-web-1 of blog is refused: it would give a container root on the server, or reach out of the Proto. Fix each line in the compose file, then try again:\n  web: privileged: gives the container root on the server; remove it";
    const db = new DatabaseSync(join(directory, "activity.db"));
    db.prepare("INSERT INTO activity (at, action, proto, service, origin, result, error) VALUES (?, ?, ?, ?, ?, 'failed', ?)").run(
      clock + 1000,
      "docker",
      "blog",
      "web",
      "docker",
      message,
    );
    db.close();

    expect((await entries(session)).map(({ action, proto, service, origin, result, error }) => ({ action, proto, service, origin, result, error }))).toEqual([
      { action: "docker", proto: "blog", service: "web", origin: "docker", result: "failed", error: message },
    ]);
  });

  it("lists the commands the Claude session of a Proto asked from its enclosure, refused or not", async () => {
    const session = await signIn();
    // As the warden writes them (ADR 0027): an action on its Proto, and a command on another Proto it refused.
    const refusal = "the enclosure of blog acts on blog alone: nebula proto stop shop is refused.";
    const db = new DatabaseSync(join(directory, "activity.db"));
    const insert = db.prepare("INSERT INTO activity (at, action, proto, service, origin, result, error) VALUES (?, ?, ?, ?, 'session', ?, ?)");
    insert.run(clock + 1000, "expose", "blog", "web", "succeeded", null);
    insert.run(clock + 2000, "nebula", "blog", null, "failed", refusal);
    db.close();

    expect((await entries(session)).map(({ action, proto, service, origin, result, error }) => ({ action, proto, service, origin, result, error }))).toEqual([
      { action: "nebula", proto: "blog", service: null, origin: "session", result: "failed", error: refusal },
      { action: "expose", proto: "blog", service: "web", origin: "session", result: "succeeded", error: null },
    ]);
  });

  it("keeps the actions of the last 90 days only", async () => {
    let session = await signIn();
    await act("shop/start", session);
    clock += 50 * DAY;
    session = await signIn();
    await act("shop/stop", session);

    // The first one is now more than 90 days old: it is gone, the second one stays.
    clock += 41 * DAY;
    session = await signIn();
    expect((await entries(session)).map((entry) => entry.action)).toEqual(["stop"]);
    await act("shop/restart", session);
    expect((await entries(session)).map((entry) => entry.action)).toEqual(["restart", "stop"]);
  });

  it("purges the actions older than 90 days from its database", async () => {
    const session = await signIn();
    await act("shop/start", session);
    clock += 91 * DAY;
    activity.record({ at: clock, action: "stop", proto: "shop", service: null, result: "succeeded", error: null });
    expect(activity.list(clock - 200 * DAY).map((entry) => entry.action)).toEqual(["stop"]);
  });
});
