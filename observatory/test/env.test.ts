import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import { installFakeNebula, protoEnv } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The variables of a Proto, its .env: the routes only call the nebula CLI, which reads and writes the file; a value
// goes to the CLI on its input, comes back only when revealed, and never reaches Activity.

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
  directory = mkdtempSync(join(tmpdir(), "observatory-env-"));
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

const DIGEST = protoEnv().sha256;
const SECRET = "s3cr3t-never-in-activity";

describe("reading the variables of a Proto", () => {
  it("gives their names as the CLI shows them, its name never read as an option, and is no action", async () => {
    const session = await signIn();
    const response = await get("/protos/shop/env", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ env: protoEnv() });
    expect((await get("/protos/--help/env", session)).status).toBe(200);
    expect(fake.calls()).toEqual(["proto env show --json -- shop", "proto env show --json -- --help"]);
    expect(entries()).toEqual([]);
  });

  it("tells when the running containers must be recreated to read the .env", async () => {
    const session = await signIn();
    fake.setEnv(protoEnv({ restart_needed: true }));
    expect(((await (await get("/protos/shop/env", session)).json()) as { env: { restart_needed: boolean } }).env.restart_needed).toBe(true);
  });

  it("reveals one value when asked, never kept nor written in Activity", async () => {
    const session = await signIn();
    fake.setEnvValue("DATABASE_URL", SECRET);
    const response = await post("/protos/shop/env/DATABASE_URL/reveal", session);
    expect(response.status).toBe(200);
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    expect(await response.json()).toEqual({ value: SECRET });
    expect(fake.calls()).toEqual(["proto env reveal --json -- shop DATABASE_URL"]);
    expect(entries()).toEqual([]);
    expect((await post("/protos/shop/env/not-a-name/reveal", session)).status).toBe(400);
  });

  it("needs a session, and its CSRF token to reveal a value", async () => {
    expect((await get("/protos/shop/env", {})).status).toBe(401);
    const session = await signIn();
    expect((await post("/protos/shop/env/DATABASE_URL/reveal", { cookie: session.cookie })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });
});

describe("changing the variables of a Proto", () => {
  it("sets one with its value on the input of the CLI, and Activity notes its name alone", async () => {
    const session = await signIn();
    const response = await post("/protos/shop/env/API_KEY", session, { value: SECRET, expect: DIGEST });
    expect(response.status).toBe(200);
    const text = await response.text();
    expect(text).not.toContain(SECRET);
    expect(JSON.parse(text)).toMatchObject({ entry: { action: "env-set", proto: "shop", variable: "API_KEY", result: "succeeded" } });
    expect(fake.calls()).toEqual([`proto env set --origin=observatory --expect=${DIGEST} -- shop API_KEY`]);
    expect(fake.envWritten()).toBe(SECRET);
    expect(JSON.stringify(entries())).not.toContain(SECRET);
    expect(entries()[0]).toMatchObject({ action: "env-set", proto: "shop", variable: "API_KEY", origin: "observatory" });
  });

  it("sets an empty value, and a new .env (none)", async () => {
    const session = await signIn();
    expect((await post("/protos/shop/env/DEBUG", session, { value: "", expect: "none" })).status).toBe(200);
    expect(fake.envWritten()).toBe("");
    expect(fake.calls()).toEqual(["proto env set --origin=observatory --expect=none -- shop DEBUG"]);
  });

  it("generates one of the length asked, 32 characters by default", async () => {
    const session = await signIn();
    expect((await post("/protos/shop/env/DB_PASSWORD/generate", session, { expect: DIGEST })).status).toBe(200);
    expect((await post("/protos/shop/env/DB_PASSWORD/generate", session, { expect: DIGEST, length: 64 })).status).toBe(200);
    expect(fake.calls()).toEqual([
      `proto env generate --origin=observatory --expect=${DIGEST} --length=32 -- shop DB_PASSWORD`,
      `proto env generate --origin=observatory --expect=${DIGEST} --length=64 -- shop DB_PASSWORD`,
    ]);
    expect(entries().map((entry) => [entry.action, entry.variable])).toEqual([
      ["env-generate", "DB_PASSWORD"],
      ["env-generate", "DB_PASSWORD"],
    ]);
  });

  it("removes one", async () => {
    const session = await signIn();
    const response = await post("/protos/shop/env/DEBUG/remove", session, { expect: DIGEST });
    expect(response.status).toBe(200);
    expect(fake.calls()).toEqual([`proto env remove --origin=observatory --expect=${DIGEST} -- shop DEBUG`]);
    expect(entries()[0]).toMatchObject({ action: "env-remove", variable: "DEBUG", result: "succeeded" });
  });

  it("explains a .env changed since it was read, by the session maybe", async () => {
    const session = await signIn();
    fake.setFailure("/home/dev/protos/shop/.env changed since it was read, by the session of shop maybe: read it again", 3);
    const response = await post("/protos/shop/env/API_KEY", session, { value: SECRET, expect: DIGEST });
    expect(response.status).toBe(502);
    const body = (await response.json()) as { error: string; changed?: boolean };
    expect(body.changed).toBe(true);
    expect(body.error).toContain("changed since it was read");
    expect(entries()[0]).toMatchObject({ action: "env-set", variable: "API_KEY", result: "failed" });
    expect(JSON.stringify(entries())).not.toContain(SECRET);
    fake.setFailure("shop has no variable DEBUG", 1);
    const removed = (await (await post("/protos/shop/env/DEBUG/remove", session, { expect: DIGEST })).json()) as { changed?: boolean };
    expect(removed.changed).toBeUndefined();
  });

  it("refuses a bad name, a value of several lines, a bad length or no SHA-256, without calling the CLI", async () => {
    const session = await signIn();
    for (const [path, body] of [
      ["/protos/shop/env/1A", { value: "x", expect: DIGEST }],
      ["/protos/shop/env/A-B/remove", { expect: DIGEST }],
      ["/protos/shop/env/API_KEY", { value: "one\ntwo", expect: DIGEST }],
      ["/protos/shop/env/API_KEY", { value: 3, expect: DIGEST }],
      ["/protos/shop/env/API_KEY", { value: "x" }],
      ["/protos/shop/env/API_KEY", { value: "x", expect: "--force" }],
      ["/protos/shop/env/API_KEY/generate", { expect: DIGEST, length: 8 }],
      ["/protos/shop/env/API_KEY/generate", { expect: DIGEST, length: "32" }],
      ["/protos/shop/env/API_KEY/remove", {}],
    ] as const) {
      expect((await post(path, session, body)).status, `${path} ${JSON.stringify(body)}`).toBe(400);
    }
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("runs one action at a time on a Proto", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const first = post("/protos/shop/env/A", session, { value: "1", expect: DIGEST });
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect((await post("/protos/shop/env/B", session, { value: "2", expect: DIGEST })).status).toBe(409);
    expect((await first).status).toBe(200);
  });
});
