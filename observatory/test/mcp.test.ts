import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import { installFakeNebula, mcpConfig } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The MCP servers of Claude (ADR 0022): the routes only call the nebula CLI, which writes the servers and
// keeps their tokens apart; a token goes to the CLI on its input, and never comes back.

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
  directory = mkdtempSync(join(tmpdir(), "observatory-mcp-"));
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

const DIGEST = "2b7e8f0c1d4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c";
const GITHUB = {
  type: "stdio",
  command: "npx",
  args: ["-y", "@modelcontextprotocol/server-github"],
  env: { GITHUB_PERSONAL_ACCESS_TOKEN: "${NEBULA_MCP_GITHUB}" },
};
const SECRET = "ghp_never_shown_again";

async function protosState(session: Session) {
  return (await (await get("/protos", session)).json()) as {
    protos: { name: string; restartNeeded: boolean }[];
    nursery: { restartNeeded: boolean };
  };
}

describe("reading the MCP servers", () => {
  it("gives the global ones as the CLI shows them, and is no action", async () => {
    const session = await signIn();
    const response = await get("/configurations/global/mcp", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ mcp: mcpConfig() });
    expect(fake.calls()).toEqual(["config mcp show --global"]);
    expect(entries()).toEqual([]);
  });

  it("gives those of a Proto, its name never read as an option, and tells a missing token", async () => {
    const session = await signIn();
    const missing = mcpConfig({ level: "proto", proto: "shop", committed: false });
    missing.servers[0]!.variables[0]!.present = false;
    missing.servers[0]!.missing = true;
    fake.setMcp(missing);
    const response = await get("/configurations/protos/shop/mcp", session);
    expect(((await response.json()) as { mcp: { servers: { missing: boolean }[] } }).mcp.servers[0]!.missing).toBe(true);
    expect((await get("/configurations/protos/--help/mcp", session)).status).toBe(200);
    expect(fake.calls()).toEqual(["config mcp show --proto=shop", "config mcp show --proto=--help"]);
  });

  it("needs a session", async () => {
    expect((await get("/configurations/global/mcp", {})).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });
});

describe("changing the MCP servers", () => {
  it("adds a global server, its token given to the CLI on its input and never answered nor written in Activity", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/mcp", session, {
      name: "github",
      server: GITHUB,
      tokens: { NEBULA_MCP_GITHUB: SECRET },
      expect: "none",
    });
    expect(response.status).toBe(200);
    const text = await response.text();
    expect(text).not.toContain(SECRET);
    expect(JSON.parse(text)).toMatchObject({ entry: { action: "config-mcp-add", proto: null, mcp: "github", result: "succeeded" } });
    expect(fake.calls()).toEqual(["config mcp set --global --expect=none --new -- github"]);
    expect(fake.calls().join("\n")).not.toContain(SECRET);
    expect(JSON.parse(fake.mcpWritten()!)).toEqual({ server: GITHUB, tokens: { NEBULA_MCP_GITHUB: SECRET } });
    expect(JSON.stringify(entries())).not.toContain(SECRET);
    expect(entries()).toMatchObject([{ action: "config-mcp-add", proto: null, mcp: "github", result: "succeeded" }]);
  });

  it("adds a server of a Proto with its token, given to the CLI at the level of that Proto alone", async () => {
    const session = await signIn();
    const response = await post("/configurations/protos/shop/mcp", session, {
      name: "github",
      server: GITHUB,
      tokens: { NEBULA_MCP_GITHUB: SECRET },
      expect: "none",
    });
    expect(response.status).toBe(200);
    expect(await response.text()).not.toContain(SECRET);
    expect(fake.calls()).toEqual(["config mcp set --proto=shop --expect=none --new -- github"]);
    expect(JSON.parse(fake.mcpWritten()!)).toEqual({ server: GITHUB, tokens: { NEBULA_MCP_GITHUB: SECRET } });
    expect(entries()).toMatchObject([{ action: "config-mcp-add", proto: "shop", mcp: "github", result: "succeeded" }]);
    expect(JSON.stringify(entries())).not.toContain(SECRET);
  });

  it("edits a server of a Proto, removing its token, and flags its session alone", async () => {
    const session = await signIn();
    const response = await post("/configurations/protos/shop/mcp/github", session, {
      server: GITHUB,
      tokens: { NEBULA_MCP_GITHUB: null },
      expect: DIGEST,
    });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "config-mcp-edit", proto: "shop", mcp: "github" } });
    expect(fake.calls()).toEqual([`config mcp set --proto=shop --expect=${DIGEST} -- github`]);
    expect(JSON.parse(fake.mcpWritten()!)).toEqual({ server: GITHUB, tokens: { NEBULA_MCP_GITHUB: null } });
    const state = await protosState(session);
    expect(state.protos.find((proto) => proto.name === "shop")?.restartNeeded).toBe(true);
    expect(state.nursery.restartNeeded).toBe(false);
  });

  it("removes a global server, and flags every session", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/mcp/linear/remove", session, { expect: DIGEST });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "config-mcp-remove", proto: null, mcp: "linear" } });
    expect(fake.calls()).toEqual([`config mcp remove --global --expect=${DIGEST} -- linear`]);
    const state = await protosState(session);
    expect(state.nursery.restartNeeded).toBe(true);
    expect(state.protos.every((proto) => proto.restartNeeded)).toBe(true);
  });

  it("tells when the servers changed since they were read", async () => {
    const session = await signIn();
    const message = "the MCP servers of /home/dev/.claude.json changed since they were read: read them again";
    fake.setFailure(message, 3);
    const response = await post("/configurations/global/mcp/linear", session, { server: GITHUB, tokens: {}, expect: DIGEST });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: message, changed: true, entry: { action: "config-mcp-edit", result: "failed" } });
    fake.setFailure("");
    const state = await protosState(session);
    expect(state.nursery.restartNeeded).toBe(false);
  });

  it("gives the refusal of the CLI as is", async () => {
    const session = await signIn();
    fake.setFailure("the MCP server github needs a command");
    const response = await post("/configurations/global/mcp", session, { name: "github", server: { type: "stdio" }, tokens: {}, expect: "none" });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: "the MCP server github needs a command" });
  });

  it("refuses a request it cannot pass to the CLI, without calling it", async () => {
    const session = await signIn();
    for (const body of [
      { name: "bad name", server: GITHUB, tokens: {}, expect: "none" },
      { name: "github", server: [1], tokens: {}, expect: "none" },
      { name: "github", server: GITHUB, tokens: { NEBULA_MCP_GITHUB: 3 }, expect: "none" },
      { name: "github", server: GITHUB, tokens: {}, expect: "nope" },
      { name: "github", server: GITHUB, tokens: [], expect: "none" },
    ]) {
      expect((await post("/configurations/global/mcp", session, body)).status).toBe(400);
    }
    expect((await post("/configurations/global/mcp/linear/remove", session, {})).status).toBe(400);
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("runs one change of the global configuration at a time", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const first = post("/configurations/global/mcp/linear/remove", session, { expect: DIGEST });
    await new Promise((resolve) => setTimeout(resolve, 50));
    const second = await post("/configurations/global/claude/claude-md", session, { text: "# x\n", expect: "none" });
    expect(second.status).toBe(409);
    expect((await first).status).toBe(200);
  });

  it("needs the CSRF token", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/mcp/linear/remove", { cookie: session.cookie }, { expect: DIGEST });
    expect(response.status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });
});
