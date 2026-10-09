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

// The code-server of a Proto, in a container of its own (ADR 0031): the Observatory starts it on demand, then the
// Device opens it at https://code.<domain>/<proto>/; it stops itself once idle, or when asked.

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
  directory = mkdtempSync(join(tmpdir(), "observatory-code-server-"));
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

function request(path: string, init: { method?: string; cookie?: string; csrf?: string } = {}) {
  const headers = new Headers({ Host: HOST });
  if (init.cookie) headers.set("Cookie", init.cookie);
  if (init.csrf) headers.set("X-CSRF-Token", init.csrf);
  return app.request(`https://${HOST}${path}`, { method: init.method ?? "GET", headers });
}

async function signIn(): Promise<Session> {
  const response = await app.request(`https://${HOST}/api/login`, {
    method: "POST",
    headers: new Headers({ Host: HOST, "Content-Type": "application/json" }),
    body: JSON.stringify({ password: vector.password }),
  });
  expect(response.status).toBe(200);
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

function act(session: Session, proto: string, verb: string) {
  return request(`/api/protos/${proto}/code-server/${verb}`, { method: "POST", ...session });
}

async function entries(session: Session) {
  const response = await request("/api/activity", { cookie: session.cookie });
  return ((await response.json()) as { entries: ActivityEntry[] }).entries;
}

describe("the code-server of a Proto", () => {
  it("needs a session and its CSRF token to start or stop", async () => {
    const session = await signIn();
    expect((await request("/api/protos/shop/code-server/start", { method: "POST" })).status).toBe(401);
    expect((await request("/api/protos/shop/code-server/start", { method: "POST", cookie: session.cookie })).status).toBe(403);
    expect((await request("/api/protos/shop/code-server/stop", { method: "POST", cookie: session.cookie })).status).toBe(403);
    expect(fake.calls().filter((call) => call.startsWith("code-server"))).toEqual([]);
  });

  it("opens: starts it through the nebula CLI, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await act(session, "shop", "start");
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "code-server-start", proto: "shop", service: null, origin: "observatory", result: "succeeded", error: null },
    });
    // After "--": whatever the name, the CLI reads it as a name, never as an option.
    expect(fake.calls()).toEqual(["code-server start -- shop"]);
  });

  it("stops it through the nebula CLI, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await act(session, "shop", "stop");
    expect(response.status).toBe(200);
    expect(fake.calls()).toEqual(["code-server stop -- shop"]);
    expect((await entries(session)).map((entry) => [entry.action, entry.proto, entry.result])).toEqual([["code-server-stop", "shop", "succeeded"]]);
  });

  it("gives the message of the CLI when it cannot start, and writes the failure in Activity", async () => {
    const session = await signIn();
    fake.setFailure("the code-server of shop did not answer within 60 seconds: it printed nothing");
    const response = await act(session, "shop", "start");
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      error: "the code-server of shop did not answer within 60 seconds: it printed nothing",
      entry: { action: "code-server-start", proto: "shop", result: "failed" },
    });
  });

  it("waits for another action on the same Proto to end", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const first = act(session, "shop", "start");
    await new Promise((resolve) => setTimeout(resolve, 50));
    const second = await act(session, "shop", "stop");
    expect(second.status).toBe(409);
    expect((await first).status).toBe(200);
  });
});
