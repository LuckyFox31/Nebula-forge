import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import { claudeConfig, installFakeNebula, proto } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The configuration of Claude (ADR 0021): the routes only call the nebula CLI, which checks and writes
// CLAUDE.md and settings.json; the Observatory notes which sessions must restart to read them.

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
  directory = mkdtempSync(join(tmpdir(), "observatory-claude-config-"));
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

const DIGEST = "1f3c9b2a8d7e6f5a4b3c2d1e0f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a";
const SETTINGS = '{\n  "model": "opus"\n}\n';

async function protosState(session: Session) {
  return (await (await get("/protos", session)).json()) as {
    protos: { name: string; restartNeeded: boolean }[];
    nursery: { session: string; restartNeeded: boolean };
  };
}

describe("reading the configuration of Claude", () => {
  it("gives the global one as the CLI shows it, and is no action", async () => {
    const session = await signIn();
    const response = await get("/configurations/global/claude", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ config: claudeConfig() });
    expect(fake.calls()).toEqual(["config show --global"]);
    expect(entries()).toEqual([]);
  });

  it("gives that of a Proto, its name never read as an option", async () => {
    const session = await signIn();
    expect((await get("/configurations/protos/shop/claude", session)).status).toBe(200);
    expect((await get("/configurations/protos/--help/claude", session)).status).toBe(200);
    expect(fake.calls()).toEqual(["config show --proto=shop", "config show --proto=--help"]);
  });

  it("gives the message of the CLI when it fails", async () => {
    const session = await signIn();
    fake.setFailure("no Proto named nope in /home/dev/protos");
    const response = await get("/configurations/protos/nope/claude", session);
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "no Proto named nope in /home/dev/protos" });
  });

  it("needs a session", async () => {
    expect((await get("/configurations/global/claude", {})).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });
});

describe("writing the configuration of Claude", () => {
  it("writes the global settings through the CLI with the digest read, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/claude/settings", session, { text: SETTINGS, expect: DIGEST });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "config-settings", proto: null, service: null, result: "succeeded" } });
    expect(fake.calls()).toEqual([`config write settings --global --expect=${DIGEST}`]);
    expect(fake.configWritten()).toBe(SETTINGS);
    expect(entries()).toMatchObject([{ action: "config-settings", proto: null, result: "succeeded" }]);
  });

  it("writes the CLAUDE.md of a Proto, none read before", async () => {
    const session = await signIn();
    const response = await post("/configurations/protos/shop/claude/claude-md", session, { text: "# Shop\n", expect: "none" });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "config-claude-md", proto: "shop", result: "succeeded" } });
    expect(fake.calls()).toEqual(["config write claude-md --proto=shop --expect=none"]);
    expect(fake.configWritten()).toBe("# Shop\n");
  });

  it("tells when the file changed since it was read, and writes the failure in Activity", async () => {
    const session = await signIn();
    const message = "/home/dev/.claude/CLAUDE.md changed since it was read: read it again";
    fake.setFailure(message, 3);
    const response = await post("/configurations/global/claude/claude-md", session, { text: "# New\n", expect: DIGEST });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: message, changed: true, entry: { action: "config-claude-md", result: "failed", error: message } });
  });

  it("gives the refusal of the CLI as is: the default mode, or settings that are no JSON object", async () => {
    const session = await signIn();
    const message = 'permissions.defaultMode is managed by Ansible ("auto"): nebula never changes it';
    fake.setFailure(message);
    const response = await post("/configurations/global/claude/settings", session, { text: '{"permissions": {"defaultMode": "default"}}', expect: DIGEST });
    expect(response.status).toBe(502);
    const body = (await response.json()) as Record<string, unknown>;
    expect(body).toMatchObject({ error: message, entry: { result: "failed" } });
    expect(body.changed).toBeUndefined();
  });

  it("refuses a body without a text or a digest", async () => {
    const session = await signIn();
    for (const body of [undefined, {}, { text: "{}" }, { expect: "none" }, { text: 3, expect: "none" }, { text: "{}", expect: "abc" }, { text: "{}", expect: DIGEST.toUpperCase() }]) {
      const response = await post("/configurations/global/claude/settings", session, body);
      expect(response.status).toBe(400);
      expect(await response.json()).toEqual({ error: "Give the text of the file and the SHA-256 of the file it replaces." });
    }
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("runs one change of the global configuration at a time, and those of a Proto with its other actions", async () => {
    const session = await signIn();
    fake.setDelay(1);
    const first = post("/configurations/global/claude/settings", session, { text: SETTINGS, expect: DIGEST });
    const onProto = post("/configurations/protos/shop/claude/settings", session, { text: SETTINGS, expect: "none" });
    await new Promise((resolve) => setTimeout(resolve, 200));
    const second = await post("/configurations/global/claude/claude-md", session, { text: "", expect: "none" });
    expect(second.status).toBe(409);
    expect(await second.json()).toEqual({ error: "An action is already running on the global configuration of Claude: wait for it to end." });
    expect((await post("/protos/shop/restart", session)).status).toBe(409);
    expect((await first).status).toBe(200);
    expect((await onProto).status).toBe(200);
  });

  it("needs a session and its CSRF token", async () => {
    const session = await signIn();
    for (const path of ["/configurations/global/claude/settings", "/configurations/protos/shop/claude/claude-md"]) {
      const body = { text: "", expect: "none" };
      expect((await post(path, {}, body)).status).toBe(401);
      expect((await post(path, { cookie: session.cookie }, body)).status).toBe(403);
    }
    expect(fake.calls()).toEqual([]);
  });
});

describe("the sessions to restart", () => {
  const before = "2026-10-04T11:59:59.000000Z";
  const after = "2026-10-04T12:00:01.000000Z";

  it("are none before any change", async () => {
    const session = await signIn();
    const state = await protosState(session);
    expect(state.protos.map((proto) => proto.restartNeeded)).toEqual([false]);
    expect(state.nursery.restartNeeded).toBe(false);
  });

  it("are every active session started before a global change, until it restarts", async () => {
    const session = await signIn();
    fake.setProtos([proto({ session_started: before }), proto({ name: "blog", session_started: before }), proto({ name: "notes", session: "inactive", session_started: null })]);
    fake.setNursery("active", before);
    expect((await post("/configurations/global/claude/settings", session, { text: SETTINGS, expect: DIGEST })).status).toBe(200);
    let state = await protosState(session);
    expect(state.protos.map((proto) => [proto.name, proto.restartNeeded])).toEqual([["shop", true], ["blog", true], ["notes", false]]);
    expect(state.nursery.restartNeeded).toBe(true);

    // Restarted: started after the change, it reads the new configuration.
    fake.setProtos([proto({ session_started: after }), proto({ name: "blog", session_started: before })]);
    fake.setNursery("active", after);
    state = await protosState(session);
    expect(state.protos.map((proto) => [proto.name, proto.restartNeeded])).toEqual([["shop", false], ["blog", true]]);
    expect(state.nursery.restartNeeded).toBe(false);
  });

  it("are the session of the Proto alone after a change of the Proto", async () => {
    const session = await signIn();
    fake.setProtos([proto({ session_started: before }), proto({ name: "blog", session_started: before })]);
    fake.setNursery("active", before);
    expect((await post("/configurations/protos/shop/claude/claude-md", session, { text: "# Shop\n", expect: "none" })).status).toBe(200);
    const state = await protosState(session);
    expect(state.protos.map((proto) => [proto.name, proto.restartNeeded])).toEqual([["shop", true], ["blog", false]]);
    expect(state.nursery.restartNeeded).toBe(false);
  });

  it("are not marked by a write that failed", async () => {
    const session = await signIn();
    fake.setProtos([proto({ session_started: before })]);
    fake.setFailure("changed since it was read", 3);
    await post("/configurations/global/claude/settings", session, { text: SETTINGS, expect: DIGEST });
    fake.setFailure("");
    expect((await protosState(session)).protos[0]!.restartNeeded).toBe(false);
  });

  it("are remembered by the database of the Observatory, which may restart meanwhile", async () => {
    const session = await signIn();
    fake.setProtos([proto({ session_started: before })]);
    expect((await post("/configurations/global/claude/settings", session, { text: SETTINGS, expect: DIGEST })).status).toBe(200);
    store.close();
    store = openStore(join(directory, "observatory.db"));
    app = createApp({ store, activity, passwordDigest: vector.digest, now: () => clock, remoteAddress: () => "172.18.0.2", codeServerUrl: "https://code.example.com", metrics: noMetrics });
    expect((await protosState(await signIn())).protos[0]!.restartNeeded).toBe(true);
  });
});
