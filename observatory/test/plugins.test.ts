import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import { newerVersion, type PluginConfig } from "../shared/plugins.ts";
import { installFakeNebula, pluginConfig } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The marketplaces and plugins of Claude (ADR 0021): the routes only call the nebula CLI, which runs claude
// plugin at the scope of the level; the names never reach it as options.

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
  directory = mkdtempSync(join(tmpdir(), "observatory-plugins-"));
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

async function protosState(session: Session) {
  return (await (await get("/protos", session)).json()) as {
    protos: { name: string; restartNeeded: boolean }[];
    nursery: { restartNeeded: boolean };
  };
}

describe("reading the plugins", () => {
  it("gives the global ones as the CLI shows them, and is no action", async () => {
    const session = await signIn();
    const response = await get("/configurations/global/plugins", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ plugins: pluginConfig() });
    expect(fake.calls()).toEqual(["config plugin show --global"]);
    expect(entries()).toEqual([]);
  });

  it("gives those of a Proto, its name never read as an option", async () => {
    const session = await signIn();
    fake.setPlugins(pluginConfig({ level: "proto", proto: "shop", committed: false }));
    const response = await get("/configurations/protos/shop/plugins", session);
    expect(((await response.json()) as { plugins: { committed: boolean } }).plugins.committed).toBe(false);
    expect((await get("/configurations/protos/--help/plugins", session)).status).toBe(200);
    expect(fake.calls()).toEqual(["config plugin show --proto=shop", "config plugin show --proto=--help"]);
  });

  it("passes on the version each marketplace offers, null when unknown", async () => {
    const session = await signIn();
    const config = pluginConfig();
    fake.setPlugins({
      ...config,
      plugins: [...config.plugins, { ...config.plugins[0]!, id: "lint@acme", name: "lint", marketplace: "acme", version: null, available_version: null }],
      available: [{ id: "fmt@acme", name: "fmt", marketplace: "acme", description: "Formats", version: "0.2.0", skills: [], duplicates: [] }],
    });
    const { plugins } = (await (await get("/configurations/global/plugins", session)).json()) as { plugins: PluginConfig };
    expect(plugins.plugins.map((plugin) => [plugin.id, plugin.version, plugin.available_version])).toEqual([
      ["mattpocock-skills@mattpocock", "1.3.0", "1.3.1"],
      ["lint@acme", null, null],
    ]);
    expect(plugins.plugins.map(newerVersion)).toEqual(["1.3.1", null]);
    expect(plugins.available[0]!.version).toBe("0.2.0");
  });

  it("needs a session", async () => {
    expect((await get("/configurations/global/plugins", {})).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });
});

describe("changing the plugins", () => {
  it("adds a global marketplace pinned on a ref, and flags every session", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/plugins/marketplaces", session, { address: " mattpocock/skills ", ref: "v1.3.0" });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "config-marketplace-add", proto: null, marketplace: "mattpocock/skills#v1.3.0", result: "succeeded" },
    });
    expect(fake.calls()).toEqual(["config plugin marketplace add --ref=v1.3.0 --global -- mattpocock/skills"]);
    const state = await protosState(session);
    expect(state.nursery.restartNeeded).toBe(true);
    expect(state.protos.every((proto) => proto.restartNeeded)).toBe(true);
  });

  it("adds a marketplace of a Proto without a ref, and flags its session alone", async () => {
    const session = await signIn();
    const response = await post("/configurations/protos/shop/plugins/marketplaces", session, { address: "-x", ref: "" });
    expect(response.status).toBe(200);
    expect(fake.calls()).toEqual(["config plugin marketplace add --proto=shop -- -x"]);
    const state = await protosState(session);
    expect(state.protos.find((proto) => proto.name === "shop")?.restartNeeded).toBe(true);
    expect(state.nursery.restartNeeded).toBe(false);
  });

  it("removes a marketplace", async () => {
    const session = await signIn();
    const response = await post("/configurations/protos/shop/plugins/marketplaces/mattpocock/remove", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "config-marketplace-remove", proto: "shop", marketplace: "mattpocock" } });
    expect(fake.calls()).toEqual(["config plugin marketplace remove --proto=shop -- mattpocock"]);
  });

  it("installs, enables, disables, updates and uninstalls a plugin, each written in Activity", async () => {
    const session = await signIn();
    for (const verb of ["install", "enable", "disable", "update", "uninstall"]) {
      const response = await post(`/configurations/global/plugins/${encodeURIComponent("mattpocock-skills@mattpocock")}/${verb}`, session);
      expect(response.status).toBe(200);
    }
    expect(fake.calls()).toEqual(
      ["install", "enable", "disable", "update", "uninstall"].map((verb) => `config plugin ${verb} --global -- mattpocock-skills@mattpocock`),
    );
    expect(entries().map((entry) => [entry.action, entry.plugin, entry.proto])).toEqual(
      ["uninstall", "update", "disable", "enable", "install"].map((verb) => [`config-plugin-${verb}`, "mattpocock-skills@mattpocock", null]),
    );
  });

  it("gives the refusal of the CLI as is", async () => {
    const session = await signIn();
    fake.setFailure('claude plugin install failed: ✘ Plugin "nope" not found in marketplace "mattpocock"');
    const response = await post("/configurations/protos/shop/plugins/nope@mattpocock/install", session);
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      error: 'claude plugin install failed: ✘ Plugin "nope" not found in marketplace "mattpocock"',
      entry: { action: "config-plugin-install", proto: "shop", plugin: "nope@mattpocock", result: "failed" },
    });
    fake.setFailure("");
    expect((await protosState(session)).protos.every((proto) => !proto.restartNeeded)).toBe(true);
  });

  it("refuses a request it cannot pass to the CLI, without calling it", async () => {
    const session = await signIn();
    expect((await post("/configurations/global/plugins/marketplaces", session, {})).status).toBe(400);
    expect((await post("/configurations/global/plugins/marketplaces", session, { address: "  " })).status).toBe(400);
    expect((await post("/configurations/global/plugins/marketplaces", session, { address: "a/b", ref: 3 })).status).toBe(400);
    expect((await post("/configurations/global/plugins/a@b/delete", session)).status).toBe(404);
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("runs one change of the global configuration at a time", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const first = post("/configurations/global/plugins/a@b/install", session);
    await new Promise((resolve) => setTimeout(resolve, 50));
    const second = await post("/configurations/global/mcp/linear/remove", session, { expect: "none" });
    expect(second.status).toBe(409);
    expect((await first).status).toBe(200);
  });

  it("needs the CSRF token", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/plugins/a@b/install", { cookie: session.cookie });
    expect(response.status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });
});
