import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import { installFakeNebula, protoBlueprint } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The Blueprint of a Proto (ADR 0033): the routes only call the nebula CLI, which reads, checks and writes
// nebula.blueprint.yml, over the Blueprint as it was read.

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
const clock = Date.UTC(2026, 9, 4, 12);

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-blueprint-"));
  savedEnv = { ...process.env };
  fake = installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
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

interface Session {
  cookie: string;
  csrf: string;
}

async function signIn(): Promise<Session> {
  const response = await app.request(`https://${HOST}/api/login`, {
    method: "POST",
    headers: { Host: HOST, "Content-Type": "application/json" },
    body: JSON.stringify({ password: vector.password }),
  });
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

function get(path: string, session: Partial<Session>) {
  const headers = new Headers({ Host: HOST });
  if (session.cookie) headers.set("Cookie", session.cookie);
  return app.request(`https://${HOST}/api${path}`, { headers });
}

function post(path: string, session: Partial<Session>, body?: unknown) {
  const headers = new Headers({ Host: HOST });
  if (session.cookie) headers.set("Cookie", session.cookie);
  if (session.csrf) headers.set("X-CSRF-Token", session.csrf);
  if (body !== undefined) headers.set("Content-Type", "application/json");
  return app.request(`https://${HOST}/api${path}`, {
    method: "POST",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

function entries(): ActivityEntry[] {
  return activity.list(clock);
}

const DIGEST = protoBlueprint().sha256;

describe("reading the Blueprint of a Proto", () => {
  it("gives it as the CLI checks it, its name never read as an option, and is no action", async () => {
    const session = await signIn();
    const response = await get("/protos/shop/blueprint", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ blueprint: protoBlueprint() });
    expect((await get("/protos/--help/blueprint", session)).status).toBe(200);
    expect(fake.calls()).toEqual(["proto blueprint show --json -- shop", "proto blueprint show --json -- --help"]);
    expect(entries()).toEqual([]);
  });

  it("gives an invalid one with its errors and the keys it ignores, and none", async () => {
    const session = await signIn();
    const check = {
      valid: false,
      version: 1,
      newer: false,
      errors: [{ line: 4, key: "previews[0].service", message: "no service api in the compose file of the Proto: its services are web" }],
      ignored: [{ line: 2, key: "guests" }],
      blueprint: null,
    };
    fake.setBlueprint(protoBlueprint({ check }));
    expect(((await (await get("/protos/shop/blueprint", session)).json()) as { blueprint: { check: unknown } }).blueprint.check).toEqual(check);
    fake.setBlueprint(protoBlueprint({ sha256: "none", check: null }));
    expect(((await (await get("/protos/shop/blueprint", session)).json()) as { blueprint: { sha256: string } }).blueprint.sha256).toBe("none");
  });

  it("needs a session", async () => {
    expect((await get("/protos/shop/blueprint", {})).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });
});

describe("exporting the Blueprint of a Proto", () => {
  it("writes it from the state of the Proto over the one read, and Activity notes it", async () => {
    const session = await signIn();
    const response = await post("/protos/shop/blueprint/export", session, { expect: DIGEST });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "blueprint-export", proto: "shop", result: "succeeded" } });
    expect(fake.calls()).toEqual([`proto blueprint export --origin=observatory --expect=${DIGEST} -- shop`]);
    expect(entries()[0]).toMatchObject({ action: "blueprint-export", proto: "shop", origin: "observatory", result: "succeeded" });
  });

  it("writes a first one (none), its name never read as an option", async () => {
    const session = await signIn();
    expect((await post("/protos/--help/blueprint/export", session, { expect: "none" })).status).toBe(200);
    expect(fake.calls()).toEqual(["proto blueprint export --origin=observatory --expect=none -- --help"]);
  });

  it("explains a Blueprint changed since it was read, by the session maybe", async () => {
    const session = await signIn();
    fake.setFailure("/home/dev/protos/shop/nebula.blueprint.yml changed since it was read, by the session of shop maybe: read it again", 3);
    const response = await post("/protos/shop/blueprint/export", session, { expect: DIGEST });
    expect(response.status).toBe(502);
    const body = (await response.json()) as { error: string; changed?: boolean };
    expect(body.changed).toBe(true);
    expect(body.error).toContain("changed since it was read");
    expect(entries()[0]).toMatchObject({ action: "blueprint-export", result: "failed" });
    fake.setFailure("no Proto named 'shop'", 1);
    expect(((await (await post("/protos/shop/blueprint/export", session, { expect: DIGEST })).json()) as { changed?: boolean }).changed).toBeUndefined();
  });

  it("refuses an export without the SHA-256 it replaces, or without its CSRF token, without calling the CLI", async () => {
    const session = await signIn();
    for (const body of [{}, { expect: "--force" }, { expect: 3 }]) {
      expect((await post("/protos/shop/blueprint/export", session, body)).status, JSON.stringify(body)).toBe(400);
    }
    expect((await post("/protos/shop/blueprint/export", { cookie: session.cookie }, { expect: DIGEST })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("runs one action at a time on a Proto", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const first = post("/protos/shop/blueprint/export", session, { expect: DIGEST });
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect((await post("/protos/shop/env/B", session, { value: "2", expect: "none" })).status).toBe(409);
    expect((await first).status).toBe(200);
  });
});
