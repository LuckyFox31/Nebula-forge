import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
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

let directory: string;
let store: Store;
let activity: ActivityStore;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;
let fake: ReturnType<typeof installFakeNebula>;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-sessions-"));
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

/** Acts on a Claude session as the interface does: POST, with the cookie and the CSRF token. */
function act(session: Session, path: string) {
  return request(`/api/sessions/${path}`, { method: "POST", ...session });
}

async function entries(session: Session) {
  const response = await request("/api/activity", { cookie: session.cookie });
  return ((await response.json()) as { entries: ActivityEntry[] }).entries;
}

describe("actions on the Claude session of a Proto", () => {
  it("need a session and its CSRF token", async () => {
    const session = await signIn();
    expect((await request("/api/sessions/shop/stop", { method: "POST" })).status).toBe(401);
    expect((await request("/api/sessions/shop/stop", { method: "POST", cookie: session.cookie })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
    expect(await entries(session)).toEqual([]);
  });

  it("start, stop and restart it through the nebula CLI, and write each one in Activity", async () => {
    const session = await signIn();
    for (const action of ["stop", "start", "restart"]) {
      const response = await act(session, `shop/${action}`);
      expect(response.status).toBe(200);
      expect(await response.json()).toMatchObject({
        entry: { action: `session-${action}`, proto: "shop", service: null, result: "succeeded", error: null },
      });
    }
    // After "--": whatever the name, the CLI reads it as a name, never as an option.
    expect(fake.calls()).toEqual(["session stop -- shop", "session start -- shop", "session restart -- shop"]);
    expect((await entries(session)).map((entry) => entry.action)).toEqual([
      "session-restart",
      "session-start",
      "session-stop",
    ]);
  });

  it("give the message of the CLI as is when it fails, and write the failure in Activity", async () => {
    const session = await signIn();
    fake.setFailure("no Proto named 'ghost' in /home/dev/protos: see nebula proto list");
    const response = await act(session, "ghost/start");
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      error: "no Proto named 'ghost' in /home/dev/protos: see nebula proto list",
      entry: { action: "session-start", proto: "ghost", result: "failed" },
    });
  });

  it("wait for another action on the same Proto to end", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const [containers, claude] = await Promise.all([
      request("/api/protos/shop/restart", { method: "POST", ...session }),
      act(session, "shop/restart"),
    ]);
    expect(containers.status).toBe(200);
    expect(claude.status).toBe(409);
    expect(fake.calls()).toEqual(["proto restart --origin=observatory -- shop"]);
  });

  it("are unknown beyond start, stop and restart", async () => {
    const session = await signIn();
    expect((await act(session, "shop/delete")).status).toBe(404);
    expect((await act(session, "shop/enable")).status).toBe(404);
    expect(fake.calls()).toEqual([]);
  });
});

describe("the session of the Nursery", () => {
  it("starts and restarts through the nebula CLI", async () => {
    const session = await signIn();
    for (const action of ["start", "restart"]) {
      const response = await act(session, `nursery/${action}`);
      expect(response.status).toBe(200);
      expect(await response.json()).toMatchObject({ entry: { action: `session-${action}`, proto: "nursery" } });
    }
    expect(fake.calls()).toEqual(["session start -- nursery", "session restart -- nursery"]);
  });

  it("is never stopped: the CLI refuses, and the refusal is written in Activity", async () => {
    const session = await signIn();
    fake.setFailure("the Nursery cannot be stopped: it is where Protos are born, and Nebula keeps it running.");
    const response = await act(session, "nursery/stop");
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      error: expect.stringContaining("the Nursery cannot be stopped"),
      entry: { action: "session-stop", proto: "nursery", result: "failed" },
    });
  });
});
