import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { openActivityStore } from "../server/activity.ts";
import { createApp } from "../server/app.ts";
import { openStore, type Store } from "../server/store.ts";
import { updateDemoState, writeDemoState } from "../demo/state.ts";
import { runDemoCommand } from "../demo/cli.ts";
import { installDuration, installProgress } from "../demo/repositories.ts";
import { DEMO_AVAILABLE, DEMO_BASE, DEMO_OWNER, DEMO_RECOVERY_KIT, DEMO_VERSION, seed, seedGuests } from "../demo/data.ts";
import { pastActivity } from "../demo/activity.ts";
import type { Account } from "../shared/account.ts";
import type { GuestsView } from "../shared/guests.ts";
import type { CleanEstimate, CleanView, Volume } from "../shared/docker.ts";
import type { ProtosState } from "../shared/protos.ts";
import type { ProtoPulses, PulsarsOverview, PulsarsState, PulseHistory, PulseList, PulseReport } from "../shared/pulsars.ts";
import { INBOX_KINDS, readHeadline, readInbox, SKY_STATES } from "../src/lib/sky.ts";
import { missingBars, pulseTotals, serverBars } from "../src/lib/sky-bars.ts";
import { demoWeather } from "../src/lib/demo-weather.ts";
import { createDemoMetrics } from "../demo/metrics.ts";
import type { Sample } from "../shared/metrics.ts";
import type { SkillList, SkillSource } from "../shared/skills.ts";
import type { ClaudeConfig } from "../shared/claude-config.ts";
import { CONNECTION_STATES, type GithubConnections, opensEveryRepository } from "../shared/github.ts";
import { DEMO_INSTALL, installConnection } from "../demo/github.ts";
import type { McpConfig } from "../shared/mcp.ts";
import type { ProtoEnv } from "../shared/env.ts";
import type { Chart, ChartList } from "../shared/charts.ts";
import { declaredButUnset, type ProtoBlueprint, undeclared } from "../shared/blueprint.ts";
import type { PluginConfig } from "../shared/plugins.ts";
import type { InstallPlan, InstallResult, RepositoryList, SelectionCheck } from "../shared/repositories.ts";
import { noMetrics } from "./no-metrics.ts";

// The demo mode runs the real server of the Observatory on the demo nebula CLI: what it answers must
// be what the server accepts, and its actions must change what it answers next.

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};
const HOST = "localhost:5173";
const DEMO_CLI = fileURLToPath(new URL("../demo/nebula.ts", import.meta.url));

let directory: string;
let store: Store;
let app: ReturnType<typeof createApp>;
let session: { cookie: string; csrf: string };
const savedEnv = { ...process.env };

beforeEach(async () => {
  directory = mkdtempSync(join(tmpdir(), "observatory-demo-"));
  process.env.NEBULA_DEMO_STATE = join(directory, "state.json");
  // Quick actions: the demo CLI otherwise takes a moment, to show actions running.
  process.env.NEBULA_DEMO_DELAY_MS = "0";
  writeDemoState(process.env.NEBULA_DEMO_STATE, seed(Date.now()));
  process.env.NEBULA_DEMO_GUESTS = join(directory, "guests.json");
  writeFileSync(process.env.NEBULA_DEMO_GUESTS, JSON.stringify(seedGuests(Date.now())));
  store = openStore(join(directory, "observatory.db"));
  app = createApp({
    store,
    activity: openActivityStore(":memory:"),
    passwordDigest: vector.digest,
    remoteAddress: () => "127.0.0.1",
    cli: DEMO_CLI,
    codeServerUrl: "https://code.example.com",
    metrics: noMetrics,
    guests: { file: process.env.NEBULA_DEMO_GUESTS, ownerEmail: DEMO_OWNER, startSync: async () => {} },
    githubUrl: "",
    version: () => DEMO_VERSION,
    available: () => DEMO_AVAILABLE,
    recoveryKit: () => DEMO_RECOVERY_KIT,
    base: () => DEMO_BASE,
  });
  const response = await request("/api/login", { method: "POST", body: { password: vector.password } });
  session = {
    cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!,
    csrf: ((await response.json()) as { csrfToken: string }).csrfToken,
  };
});

afterEach(() => {
  store.close();
  rmSync(directory, { recursive: true, force: true });
  process.env = { ...savedEnv };
});

function request(path: string, init: { method?: string; body?: unknown } = {}) {
  const headers = new Headers({ Host: HOST });
  if (session) {
    headers.set("Cookie", session.cookie);
    headers.set("X-CSRF-Token", session.csrf);
  }
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  return app.request(`http://${HOST}${path}`, {
    method: init.method ?? "GET",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
}

async function json<T>(path: string): Promise<T> {
  const response = await request(path);
  expect(response.status, await response.clone().text()).toBe(200);
  return (await response.json()) as T;
}

describe("demo nebula CLI", () => {
  it("gives the email of the owner, the version of Nebula and a new one to the page Account", async () => {
    expect(await json<{ email: string | null }>("/api/account")).toEqual({
      email: DEMO_OWNER,
      version: DEMO_VERSION,
      available: DEMO_AVAILABLE,
      recoveryKit: DEMO_RECOVERY_KIT,
      base: DEMO_BASE,
    });
  });

  it("gives Protos in every state, and the Nursery", async () => {
    const { protos, nursery } = await json<ProtosState>("/api/protos");
    const statuses = new Set(protos.map((proto) => proto.status));
    expect(statuses).toEqual(new Set(["running", "stopped", "partial"]));
    expect(protos.some((proto) => proto.error !== null)).toBe(true);
    expect(protos.some((proto) => proto.previews.length > 1)).toBe(true);
    expect(protos.some((proto) => proto.github === null)).toBe(true);
    expect(protos.some((proto) => proto.github_access?.state === "lost")).toBe(true);
    expect(protos.some((proto) => proto.github_access?.origin_outdated)).toBe(true);
    expect(protos.every((proto) => proto.codeServerUrl.startsWith(`https://code.example.com/${proto.name}/?folder=`))).toBe(true);
    expect(new Set(protos.map((proto) => proto.code_server))).toEqual(new Set(["running", "stopped"]));
    expect(nursery.session).toBe("active");
  });

  it("starts and stops the code-server of a Proto", async () => {
    const codeServer = async () => (await json<ProtosState>("/api/protos")).protos.find((proto) => proto.name === "blog")!.code_server;
    expect(await codeServer()).toBe("stopped");
    expect((await request("/api/protos/blog/code-server/start", { method: "POST" })).status).toBe(200);
    expect(await codeServer()).toBe("running");
    expect((await request("/api/protos/blog/code-server/stop", { method: "POST" })).status).toBe(200);
    expect(await codeServer()).toBe("stopped");
  });

  it("gives Pulsars, paused or not, each with its last Pulse, failed ones included", async () => {
    const { pulsars, paused } = await json<PulsarsState>("/api/protos/shop/pulsars");
    expect(paused).toBe(false);
    expect(pulsars.some((pulsar) => pulsar.kind === "claude")).toBe(true);
    expect(pulsars.some((pulsar) => !pulsar.enabled && pulsar.next === null)).toBe(true);
    expect(pulsars.every((pulsar) => pulsar.lastPulse !== null)).toBe(true);
    const { pulses } = await json<PulseList>(`/api/protos/shop/pulsars/${pulsars[0]!.name}/pulses`);
    expect(pulses.length).toBeGreaterThan(3);
    expect(pulses.every((pulse) => pulse.pulsar === pulsars[0]!.name)).toBe(true);
    // Newest first, as the CLI orders them.
    expect([...pulses].sort((a, b) => b.started.localeCompare(a.started))).toEqual(pulses);
    const all = (await Promise.all(["shop", "atlas", "blog"].map((proto) => json<PulsarsState>(`/api/protos/${proto}/pulsars`))))
      .flatMap((state) => state.pulsars);
    expect(all.some((pulsar) => pulsar.lastPulse?.status === "failure")).toBe(true);
  });

  it("gives the Pulses of shop over 90 days: passed, stopped by the quota, failed and skipped, a pull request among them", async () => {
    const { days, from, pulses } = await json<ProtoPulses>("/api/protos/shop/pulses");
    expect(days).toBe(90);
    expect(pulses.every((pulse) => pulse.proto === "shop" && Date.parse(pulse.started) >= from)).toBe(true);
    // Back to the start of the 90 days, newest first.
    expect(Math.min(...pulses.map((pulse) => Date.parse(pulse.started))) - from).toBeLessThan(7 * 24 * 60 * 60 * 1000);
    expect([...pulses].sort((a, b) => b.started.localeCompare(a.started))).toEqual(pulses);
    for (const status of ["success", "quota", "failure", "skipped"]) expect(pulses.some((pulse) => pulse.status === status)).toBe(true);
    expect(pulses.some((pulse) => pulse.pull_request !== null)).toBe(true);
    expect(new Set(pulses.map((pulse) => pulse.pulsar))).toEqual(new Set(["nightly-tests", "deps-update", "weekly-report"]));
  });

  it("fills the Inbox with an item of each kind", async () => {
    const { protos } = await json<ProtosState>("/api/protos");
    const pulsars = await json<PulsarsOverview>("/api/pulsars");
    const { guests } = await json<GuestsView>("/api/guests");
    expect(pulsars.pulsars.map((pulsar) => pulsar.proto)).toEqual(expect.arrayContaining(["shop", "atlas", "blog", "first-light"]));
    const { connections, disconnected = [] } = await json<GithubConnections>("/api/github/connections");
    const { available, recoveryKit, base } = await json<Account>("/api/account");
    const inbox = readInbox({ now: Date.now(), sample: null, listening: null, protos, pulsars, guests, connections, disconnected, available, recoveryKit, base });
    // The account disconnected on purpose, on which notes depends, is one of them.
    expect(protos.find((proto) => proto.name === "notes")!.github_access).toMatchObject({ state: "lost", cause: "disconnected" });
    expect(inbox.filter((item) => item.kind === "github-connection").map((item) => [item.account, item.protos])).toEqual([
      ["former-client", ["notes"]],
      ["restored-org", []],
      ["octocat", ["sketch"]],
    ]);
    // But the organization of the Protos to connect: it is, in the demo (NEBULA_DEMO_FIRST_LAUNCH shows the Observatory before).
    expect(new Set(inbox.map((item) => item.kind))).toEqual(new Set(INBOX_KINDS.filter((kind) => kind !== "github-organization")));
    // The failures of health-check go through a skipped Pulse.
    const failing = inbox.find((item) => item.kind === "pulsar-failing");
    expect(failing).toMatchObject({ proto: "atlas", pulsar: "health-check", failures: 3 });
    expect((failing as unknown as { last: { status: string } }).last.status).toBe("failure");
  });

  it("gives every weather of the headline through the switch of the demo, from its own data and samples", async () => {
    const { protos } = await json<ProtosState>("/api/protos");
    const pulsars = await json<PulsarsOverview>("/api/pulsars");
    const { guests } = await json<GuestsView>("/api/guests");
    const metrics = createDemoMetrics(() => protos.filter((proto) => proto.status !== "stopped").map((proto) => proto.name), () => 0, 60_000);
    const seen: { sample: Sample | null } = { sample: null };
    const unsubscribe = metrics.subscribe((sent) => (seen.sample = sent));
    unsubscribe();
    metrics.stop();
    // The server of the demo booted 12 days before it started.
    expect(seen.sample?.uptime).toBeGreaterThan(12 * 86_400);
    const { connections, disconnected = [] } = await json<GithubConnections>("/api/github/connections");
    const snapshot = { now: Date.now(), sample: seen.sample, listening: Date.now(), protos, pulsars, guests, connections, disconnected };
    // The demo data break atlas: turbulence, until the switch changes the weather.
    expect(readHeadline(snapshot)?.state).toBe("turbulence");
    for (const state of SKY_STATES) expect(readHeadline(demoWeather(snapshot, state))?.state).toBe(state);
  });

  it("gives the sky of 12 and 24 hours with their maximum, a brief peak and an hour without data, and the Pulses by hour", async () => {
    const metrics = createDemoMetrics(() => ["shop", "atlas"], () => 0, 60_000);
    const hours = metrics.history("12h", "1h");
    const halfHours = metrics.history("24h", "30m");
    metrics.stop();
    const cpu = serverBars(hours, "cpu");
    expect(cpu).toHaveLength(12);
    // The Observatory of the demo stopped for over an hour, 9 hours ago.
    expect(missingBars(cpu)).toBeGreaterThanOrEqual(1);
    // A peak of a few minutes turns its hour red while its average stays low.
    expect(cpu.some((bar) => bar.tone === "bad" && bar.height! < 0.5)).toBe(true);
    expect(hours.protos.atlas!.every((point) => point.max.memory >= point.memory)).toBe(true);
    expect(serverBars(halfHours, "memory")).toHaveLength(48);
    expect(halfHours.server.length).toBeGreaterThan(40);

    const pulses = await json<PulseHistory>("/api/pulses/history");
    expect(pulses.slots).toHaveLength(12);
    expect(pulseTotals(pulses).failing).toContainEqual({ proto: "atlas", pulsar: "health-check" });
    expect((await json<PulseHistory>("/api/pulses/history?range=24h&step=30m")).slots).toHaveLength(48);
  });

  it("gives the report of a Pulse", async () => {
    const { pulses } = await json<PulseList>("/api/protos/shop/pulsars/nightly-tests/pulses");
    const { pulse } = await json<{ pulse: PulseReport }>(`/api/pulses/${pulses[0]!.id}`);
    expect(pulse.id).toBe(pulses[0]!.id);
    expect(pulse.output).not.toBe("");
  });

  it("gives volumes, orphan ones included, and the space a clean would free", async () => {
    const { volumes } = await json<{ volumes: Volume[] }>("/api/volumes");
    expect(volumes.some((volume) => volume.status === "orphan")).toBe(true);
    expect(volumes.some((volume) => volume.size === null)).toBe(true);
    const { estimate } = await json<{ estimate: CleanEstimate }>("/api/docker/clean");
    expect(estimate.total).toBe(estimate.images.bytes + estimate.containers.bytes + estimate.build_cache.bytes);
    expect(estimate.total).toBeGreaterThan(0);
  });

  it("cleans Docker: the bytes freed are those of the estimate, kept in Activity, and nothing is left to free", async () => {
    const { estimate } = await json<{ estimate: CleanEstimate }>("/api/docker/clean");
    const response = await request("/api/docker/clean", { method: "POST" });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ freed: estimate.total, entry: { action: "docker-clean", freed: estimate.total } });
    const after = await json<CleanView>("/api/docker/clean");
    expect(after.estimate.total).toBe(0);
    expect(after.cleans[0]).toMatchObject({ action: "docker-clean", freed: estimate.total });
  });

  it("proposes a subdomain and the ports of a service for its Preview", async () => {
    const { proposal } = await json<{ proposal: { subdomain: string; ports: number[] } }>("/api/protos/shop/services/api/preview");
    expect(proposal.ports.length).toBeGreaterThan(0);
  });

  it("starts a stopped Proto, and says so in Activity", async () => {
    const response = await request("/api/protos/blog/start", { method: "POST" });
    expect(response.status).toBe(200);
    const { protos } = await json<ProtosState>("/api/protos");
    const blog = protos.find((proto) => proto.name === "blog")!;
    expect(blog.status).toBe("running");
    expect(blog.services.every((service) => service.state === "running")).toBe(true);
  });

  it("gives a Privileged Proto and a request, approves the request with the password, and revokes it", async () => {
    const protosOf = async () => ((await (await request("/api/protos")).json()) as ProtosState).protos;
    const before = await protosOf();
    expect(before.find((proto) => proto.name === "notes")).toMatchObject({ privileged: true, privileged_request: null });
    expect(before.find((proto) => proto.name === "atlas")).toMatchObject({ privileged: false, privileged_request: { origin: "session" } });
    expect((await request("/api/protos/atlas/privileged/approve", { method: "POST", body: { password: "wrong" } })).status).toBe(403);
    expect((await request("/api/protos/atlas/privileged/approve", { method: "POST", body: { password: vector.password } })).status).toBe(200);
    expect((await protosOf()).find((proto) => proto.name === "atlas")).toMatchObject({ privileged: true, privileged_request: null });
    expect((await request("/api/protos/atlas/privileged/revoke", { method: "POST", body: { password: vector.password } })).status).toBe(200);
    const revoked = (await protosOf()).find((proto) => proto.name === "atlas")!;
    expect([revoked.privileged, revoked.status]).toEqual([false, "stopped"]);
    const refused = await request("/api/protos/atlas/privileged/revoke", { method: "POST", body: { password: vector.password } });
    expect(((await refused.json()) as { error: string }).error).toBe("atlas is not a Privileged Proto");
  });

  it("gives each Proto its memory, one at its ceiling, and sets a ceiling then the default one again", async () => {
    const protosOf = async () => ((await (await request("/api/protos")).json()) as ProtosState).protos;
    const atlas = (await protosOf()).find((proto) => proto.name === "atlas")!;
    expect(atlas.memory).toMatchObject({ custom: true, limit: 2 * 2 ** 30, oom_kills: 3 });
    expect((await request("/api/protos/blog/memory-limit", { method: "POST", body: { memory: 4 * 2 ** 30 } })).status).toBe(200);
    expect((await protosOf()).find((proto) => proto.name === "blog")!.memory).toMatchObject({ custom: true, limit: 4 * 2 ** 30 });
    expect((await request("/api/protos/blog/memory-limit", { method: "POST", body: { memory: null } })).status).toBe(200);
    expect((await protosOf()).find((proto) => proto.name === "blog")!.memory).toMatchObject({ custom: false, limit: 8 * 2 ** 30 });
    const refused = await request("/api/protos/blog/memory-limit", { method: "POST", body: { memory: 64 * 2 ** 30 } });
    expect(((await refused.json()) as { error: string }).error).toBe("64.0 GiB is more than the memory of the server, 16.0 GiB");
  });

  it("creates a Pulsar, which then shows with the others", async () => {
    const response = await request("/api/protos/notes/pulsars", {
      method: "POST",
      body: { name: "lint", kind: "shell", text: "npm run lint", schedule: "*-*-* 06:00:00" },
    });
    expect(response.status, await response.clone().text()).toBe(200);
    const { pulsars } = await json<PulsarsState>("/api/protos/notes/pulsars");
    expect(pulsars.find((pulsar) => pulsar.name === "lint")).toMatchObject({ command: "npm run lint", enabled: true });
  });

  it("refuses what the real CLI refuses, with a message the server puts on its field", async () => {
    const reserved = await request("/api/protos", { method: "POST", body: { name: "nursery" } });
    expect(reserved.status).toBe(502);
    expect(((await reserved.json()) as { error: string }).error).toMatch(/reserved/);
    const schedule = await request("/api/protos/shop/pulsars", {
      method: "POST",
      body: { name: "bad", kind: "shell", text: "true", schedule: "whenever" },
    });
    expect(await schedule.json()).toMatchObject({ field: "schedule" });
  });

  it("creates and deletes a Proto, its volumes erased when asked", async () => {
    expect((await request("/api/protos", { method: "POST", body: { name: "garden" } })).status).toBe(200);
    expect((await json<ProtosState>("/api/protos")).protos.some((proto) => proto.name === "garden")).toBe(true);
    const deleted = await request("/api/protos/shop/delete", { method: "POST", body: { confirm: "shop", volumes: true } });
    expect(deleted.status).toBe(200);
    expect((await json<ProtosState>("/api/protos")).protos.some((proto) => proto.name === "shop")).toBe(false);
    const { volumes } = await json<{ volumes: Volume[] }>("/api/volumes");
    expect(volumes.some((volume) => volume.proto === "shop")).toBe(false);
  });

  it("creates a Proto in a connected account that allows it, one without the access to its repository, and refuses the others", async () => {
    const { connections } = await json<GithubConnections>("/api/github/connections");
    expect(connections.filter((each) => each.creation_refusal === null).map((each) => each.account)).toEqual(["nebula-protos", "acme-studio", "design-lab"]);
    expect(new Set(connections.map((each) => each.creation_refusal))).toEqual(new Set([null, "personal-account", "permission", "unavailable"]));
    const granted = await request("/api/protos", { method: "POST", body: { name: "poster", account: "design-lab" } });
    expect(await granted.json()).toMatchObject({ warning: null });
    const missing = await request("/api/protos", { method: "POST", body: { name: "banner", account: "acme-studio" } });
    expect(((await missing.json()) as { warning: string }).warning).toContain("grant it on GitHub");
    const { protos } = await json<ProtosState>("/api/protos");
    expect(protos.find((proto) => proto.name === "banner")?.github).toBe("https://github.com/acme-studio/banner");
    expect((await request("/api/protos", { method: "POST", body: { name: "nope", account: "octocat" } })).status).toBe(502);
  });

  it("gives Guests, one expired and one for good, and invites one more", async () => {
    const { guests, protos, ownerEmail } = await json<GuestsView>("/api/guests");
    expect(ownerEmail).toBe(DEMO_OWNER);
    expect(guests.some((guest) => guest.expiresAt === null)).toBe(true);
    expect(guests.some((guest) => guest.expiresAt !== null && Date.parse(guest.expiresAt) < Date.now())).toBe(true);
    expect(protos.shop?.requireMfa).toBe(true);
    const invited = await request("/api/guests", { method: "POST", body: { email: "erin@example.org", protos: ["notes"], length: { duration: "1w" } } });
    expect(invited.status, await invited.clone().text()).toBe(200);
    expect((await json<GuestsView>("/api/guests")).guests).toHaveLength(guests.length + 1);
  });

  it("takes a deleted Proto out of the Guests, who stay", async () => {
    expect((await request("/api/protos/shop/delete", { method: "POST", body: { confirm: "shop", volumes: false } })).status).toBe(200);
    const { guests, protos } = await json<GuestsView>("/api/guests");
    expect(guests.find((guest) => guest.email === "alice@client.example")?.protos).toEqual([]);
    expect(guests.find((guest) => guest.email === "bob@studio.example")?.protos).toEqual(["atlas"]);
    expect(protos.shop).toBeUndefined();
  });

  it("writes the configuration of Claude with the digest read, refusing the default mode, then asks to restart the sessions", async () => {
    const { config } = await json<{ config: ClaudeConfig }>("/api/configurations/global/claude");
    expect(config.managed).toEqual({ "permissions.defaultMode": "auto" });
    expect(config.claude_md.text).toMatch(/Rules/);
    const settings = { text: '{"model": "opus"}', expect: config.settings.sha256 };
    const refused = await request("/api/configurations/global/claude/settings", { method: "POST", body: { ...settings, text: '{"permissions": {"defaultMode": "default"}}' } });
    expect(refused.status).toBe(502);
    expect(((await refused.json()) as { error: string }).error).toMatch(/permissions.defaultMode is managed by Ansible/);
    expect((await request("/api/configurations/global/claude/settings", { method: "POST", body: settings })).status).toBe(200);
    const changed = await request("/api/configurations/global/claude/settings", { method: "POST", body: settings });
    expect(changed.status).toBe(502);
    expect(await changed.json()).toMatchObject({ changed: true });
    const written = (await json<{ config: ClaudeConfig }>("/api/configurations/global/claude")).config.settings.text;
    expect(JSON.parse(written)).toEqual({ model: "opus", permissions: { defaultMode: "auto" } });

    let state = await json<ProtosState>("/api/protos");
    expect(state.nursery.restartNeeded).toBe(true);
    expect(state.protos.filter((proto) => proto.session === "active").every((proto) => proto.restartNeeded)).toBe(true);
    expect((await request("/api/sessions/nursery/restart", { method: "POST" })).status).toBe(200);
    state = await json<ProtosState>("/api/protos");
    expect(state.nursery.restartNeeded).toBe(false);

    const shop = (await json<{ config: ClaudeConfig }>("/api/configurations/protos/shop/claude")).config;
    expect(shop.claude_md.committed).toBe(false);
    expect((await request("/api/configurations/protos/shop/claude/claude-md", { method: "POST", body: { text: "# Shop\n", expect: shop.claude_md.sha256 } })).status).toBe(200);
  });

  it("adds, edits and removes MCP servers, never giving a token back, and tells a missing one", async () => {
    let { mcp } = await json<{ mcp: McpConfig }>("/api/configurations/global/mcp");
    expect(mcp.servers.some((server) => server.missing)).toBe(true);
    const server = { type: "stdio", command: "npx", args: ["-y", "@modelcontextprotocol/server-github"], env: { GITHUB_TOKEN: "${NEBULA_MCP_GITHUB}" } };
    const added = await request("/api/configurations/global/mcp", {
      method: "POST",
      body: { name: "github-demo", server, tokens: { NEBULA_MCP_GITHUB: "ghp_demo_secret" }, expect: mcp.sha256 },
    });
    expect(added.status).toBe(200);
    expect(await added.text()).not.toContain("ghp_demo_secret");
    const again = await request("/api/configurations/global/mcp", {
      method: "POST",
      body: { name: "github-demo", server, tokens: {}, expect: mcp.sha256 },
    });
    expect(again.status).toBe(502);
    const stale = await request("/api/configurations/global/mcp/github-demo/remove", { method: "POST", body: { expect: mcp.sha256 } });
    expect(stale.status).toBe(502);
    expect(await stale.json()).toMatchObject({ changed: true });
    const read = await request("/api/configurations/global/mcp");
    const text = await read.text();
    expect(text).not.toContain("ghp_demo_secret");
    mcp = (JSON.parse(text) as { mcp: McpConfig }).mcp;
    expect(mcp.servers.find((entry) => entry.name === "github-demo")).toMatchObject({ missing: false, variables: [{ name: "NEBULA_MCP_GITHUB", token: true, present: true }] });
    const refused = await request("/api/configurations/global/mcp/github-demo", {
      method: "POST",
      body: { server, tokens: { GITHUB_TOKEN: "x" }, expect: mcp.sha256 },
    });
    expect(refused.status).toBe(502);
    expect(((await refused.json()) as { error: string }).error).toMatch(/NEBULA_MCP_/);
    expect((await request("/api/configurations/global/mcp/github-demo/remove", { method: "POST", body: { expect: mcp.sha256 } })).status).toBe(200);
    expect((await json<{ mcp: McpConfig }>("/api/configurations/global/mcp")).mcp.servers.some((entry) => entry.name === "github-demo")).toBe(false);
    expect((await json<ProtosState>("/api/protos")).nursery.restartNeeded).toBe(true);

    const shop = (await json<{ mcp: McpConfig }>("/api/configurations/protos/shop/mcp")).mcp;
    expect(shop).toMatchObject({ level: "proto", proto: "shop", committed: false });
  });

  it("lists the Charts of a Proto, opens a readable one, refuses an unreadable one, and creates and saves them", async () => {
    const { charts } = await json<{ charts: ChartList }>("/api/protos/shop/charts");
    expect(charts.charts.map((chart) => [chart.name, chart.status])).toEqual([
      ["architecture", "readable"],
      ["checkout", "readable"],
      ["legacy-flow", "unreadable"],
    ]);
    const { chart } = await json<{ chart: Chart }>("/api/protos/shop/charts/architecture");
    expect((JSON.parse(chart.content) as { elements: unknown[] }).elements.length).toBeGreaterThan(3);
    expect(chart.sha256).toBe(charts.charts[0]!.sha256);
    const unreadable = await request("/api/protos/shop/charts/legacy-flow");
    expect(unreadable.status).toBe(502);
    expect(await unreadable.json()).toMatchObject({ unreadable: true, line: 3 });
    const created = await request("/api/protos/shop/charts", { method: "POST", body: { name: "notes" } });
    expect(created.status).toBe(200);
    const { sha256 } = (await created.json()) as { sha256: string };
    expect((await request("/api/protos/shop/charts", { method: "POST", body: { name: "notes" } })).status).toBe(502);
    const content = chart.content.replace("Browser", "Phone");
    const saved = await request("/api/protos/shop/charts/notes", { method: "POST", body: { content, expect: sha256 } });
    expect(saved.status).toBe(200);
    const stale = await request("/api/protos/shop/charts/notes", { method: "POST", body: { content, expect: sha256 } });
    expect(await stale.json()).toMatchObject({ changed: true });
    expect((await json<{ chart: Chart }>("/api/protos/shop/charts/notes")).chart.content).toBe(content);
    // Above the ceiling of the Charts, its images included: refused, nothing written.
    expect(charts.max_size).toBe(5 * 2 ** 20);
    const latest = (await json<{ chart: Chart }>("/api/protos/shop/charts/notes")).chart;
    const heavy = JSON.stringify({ ...(JSON.parse(content) as object), files: { image: { dataURL: "A".repeat(latest.max_size) } } });
    const refused = await request("/api/protos/shop/charts/notes", { method: "POST", body: { content: heavy, expect: latest.sha256 } });
    expect(refused.status).toBe(502);
    expect(await refused.json()).toMatchObject({ tooLarge: true, error: expect.stringContaining("above the ceiling of 5.0 MiB") });
    expect((await json<{ chart: Chart }>("/api/protos/shop/charts/notes")).chart.content).toBe(content);
    expect((await json<{ charts: ChartList }>("/api/protos/blog/charts")).charts.charts).toEqual([]);
  });

  it("renames and removes the Charts of a Proto, refusing a name taken and a Chart changed since read", async () => {
    const { charts } = await json<{ charts: ChartList }>("/api/protos/shop/charts");
    const [architecture, checkout, legacy] = charts.charts;
    const taken = await request("/api/protos/shop/charts/architecture/rename", { method: "POST", body: { name: "checkout", expect: architecture!.sha256 } });
    expect(taken.status).toBe(502);
    expect(await taken.json()).toMatchObject({ error: expect.stringContaining("has a Chart named 'checkout' already") });
    const renamed = await request("/api/protos/shop/charts/architecture/rename", { method: "POST", body: { name: "overview", expect: architecture!.sha256 } });
    expect(renamed.status).toBe(200);
    const stale = await request("/api/protos/shop/charts/checkout/remove", { method: "POST", body: { expect: architecture!.sha256 } });
    expect(await stale.json()).toMatchObject({ changed: true });
    expect((await request("/api/protos/shop/charts/checkout/remove", { method: "POST", body: { expect: checkout!.sha256 } })).status).toBe(200);
    expect((await request("/api/protos/shop/charts/legacy-flow/remove", { method: "POST", body: { expect: legacy!.sha256 } })).status).toBe(200);
    const after = (await json<{ charts: ChartList }>("/api/protos/shop/charts")).charts.charts;
    expect(after.map((chart) => [chart.name, chart.sha256])).toEqual([["overview", architecture!.sha256]]);
  });

  it("gives the variables of a Proto without their values, reveals one, and sets, generates and removes them", async () => {
    let { env } = await json<{ env: ProtoEnv }>("/api/protos/shop/env");
    expect(env.variables.map((variable) => variable.name)).toContain("DATABASE_URL");
    expect(env.variables.find((variable) => variable.name === "DEBUG")?.empty).toBe(true);
    // Changed after its containers started, as the mockup of the tab Variables shows it.
    expect(env.restart_needed).toBe(true);
    expect(JSON.stringify(env)).not.toContain("demo-password");
    const revealed = await request("/api/protos/shop/env/DATABASE_URL/reveal", { method: "POST" });
    expect(((await revealed.json()) as { value: string }).value).toContain("demo-password");
    const set = await request("/api/protos/shop/env/API_KEY", { method: "POST", body: { value: "demo-key", expect: env.sha256 } });
    expect(set.status).toBe(200);
    expect(await set.text()).not.toContain("demo-key");
    const stale = await request("/api/protos/shop/env/API_KEY/remove", { method: "POST", body: { expect: env.sha256 } });
    expect(stale.status).toBe(502);
    expect(await stale.json()).toMatchObject({ changed: true });
    env = (await json<{ env: ProtoEnv }>("/api/protos/shop/env")).env;
    expect(env.restart_needed).toBe(true);
    expect((await request("/api/protos/shop/env/API_KEY/generate", { method: "POST", body: { expect: env.sha256 } })).status).toBe(200);
    const generated = ((await (await request("/api/protos/shop/env/API_KEY/reveal", { method: "POST" })).json()) as { value: string }).value;
    expect(generated).toMatch(/^[A-Za-z0-9]{32}$/);
    env = (await json<{ env: ProtoEnv }>("/api/protos/shop/env")).env;
    expect((await request("/api/protos/shop/env/API_KEY/remove", { method: "POST", body: { expect: env.sha256 } })).status).toBe(200);
    expect((await request("/api/protos/shop/restart", { method: "POST" })).status).toBe(200);
    env = (await json<{ env: ProtoEnv }>("/api/protos/shop/env")).env;
    expect(env).toMatchObject({ restart_needed: false });
    expect(env.variables.some((variable) => variable.name === "API_KEY")).toBe(false);
    expect((await json<{ env: ProtoEnv }>("/api/protos/blog/env")).env).toMatchObject({ sha256: "none", variables: [] });
  });

  it("shows the Blueprint of a Proto, and exports one from the state of another, never with a value", async () => {
    const shop = (await json<{ blueprint: ProtoBlueprint }>("/api/protos/shop/blueprint")).blueprint;
    expect(shop.check).toMatchObject({ valid: true, version: 1 });
    expect(shop.check?.blueprint?.env.map((variable) => variable.mode)).toEqual(["default", "provide", "generate", "provide"]);
    // Its Pulsars whose settings an export leaves out, by name.
    expect(shop.unexported).toEqual([
      { pulsar: "deps-update", settings: ["model", "timeout", "modify"] },
      { pulsar: "weekly-report", settings: ["model", "max_turns"] },
    ]);
    let blog = (await json<{ blueprint: ProtoBlueprint }>("/api/protos/blog/blueprint")).blueprint;
    expect(blog).toMatchObject({ sha256: "none", check: null });
    const exported = await request("/api/protos/blog/blueprint/export", { method: "POST", body: { expect: "none" } });
    expect(exported.status).toBe(200);
    blog = (await json<{ blueprint: ProtoBlueprint }>("/api/protos/blog/blueprint")).blueprint;
    expect(blog.check).toMatchObject({ valid: true });
    expect(blog.check?.blueprint?.version).toBe(1);
    const stale = await request("/api/protos/blog/blueprint/export", { method: "POST", body: { expect: "none" } });
    expect(stale.status).toBe(502);
    expect(await stale.json()).toMatchObject({ changed: true });
    const atlas = await request("/api/protos/atlas/blueprint/export", { method: "POST", body: { expect: "none" } });
    expect(atlas.status).toBe(200);
    const written = (await json<{ blueprint: ProtoBlueprint }>("/api/protos/atlas/blueprint")).blueprint;
    expect(written.check?.blueprint?.env).toEqual([{ name: "MAPBOX_TOKEN", description: null, mode: "provide", default: null }]);
    expect(JSON.stringify(written)).not.toContain("pk.demo");
  });

  it("declares variables in the Blueprint of a Proto, a default only marked as no secret, and tells those its .env lacks", async () => {
    const read = async (proto: string) => (await json<{ blueprint: ProtoBlueprint }>(`/api/protos/${proto}/blueprint`)).blueprint;
    const env = (await json<{ env: ProtoEnv }>("/api/protos/shop/env")).env;
    let shop = await read("shop");
    expect(declaredButUnset(shop.check!.blueprint, env)).toEqual([{ name: "SMTP_URL", missing: true }]);
    expect(undeclared(shop.check!.blueprint, env)).toEqual(["DEBUG"]);
    const declare = (proto: string, body: Record<string, unknown>) => request(`/api/protos/${proto}/blueprint/declare`, { method: "POST", body });
    expect((await declare("shop", { expect: shop.sha256, fromEnv: true })).status).toBe(200);
    shop = await read("shop");
    expect(undeclared(shop.check!.blueprint, env)).toEqual([]);
    expect(shop.check!.blueprint!.env.at(-1)).toEqual({ name: "DEBUG", description: null, mode: "provide", default: null });
    expect((await declare("shop", { expect: shop.sha256, variable: "LOCALE", mode: "default", default: "fr-FR" })).status).toBe(400);
    expect((await declare("shop", { expect: shop.sha256, variable: "LOCALE", mode: "default", default: "fr-FR", notSecret: true })).status).toBe(200);
    const stale = await declare("shop", { expect: shop.sha256, variable: "OTHER" });
    expect(stale.status).toBe(502);
    expect(await stale.json()).toMatchObject({ changed: true });
    shop = await read("shop");
    expect(shop.check!.blueprint!.env.at(-1)).toEqual({ name: "LOCALE", description: null, mode: "default", default: "fr-FR" });
    // A Proto without a Blueprint gets one.
    expect((await declare("blog", { expect: "none", variable: "SECRET", mode: "generate", description: "Signs the sessions." })).status).toBe(200);
    expect((await read("blog")).check!.blueprint!.env).toEqual([{ name: "SECRET", description: "Signs the sessions.", mode: "generate", default: null }]);
  });

  it("keeps the tokens of each level apart: a Proto finds the global ones, never those of another Proto", async () => {
    const server = (token: string) => ({ type: "http", url: "https://mcp.example.com/mcp", headers: { Authorization: `Bearer \${${token}}` } });
    const level = async (path: string) => (await json<{ mcp: McpConfig }>(`/api/configurations/${path}/mcp`)).mcp;
    const missing = async (path: string, name: string) => (await level(path)).servers.find((entry) => entry.name === name)?.missing;
    const add = async (path: string, name: string, token: string, value?: string) =>
      (await request(`/api/configurations/${path}/mcp`, {
        method: "POST",
        body: { name, server: server(token), tokens: value === undefined ? {} : { [token]: value }, expect: (await level(path)).sha256 },
      })).status;

    expect((await level("global")).tokens_file).toBe("/home/dev/.config/nebula/mcp.env");
    expect((await level("protos/shop")).tokens_file).toBe("/home/dev/.config/nebula/mcp/shop.env");
    expect(await add("protos/shop", "tracker", "NEBULA_MCP_TRACKER", "shop-secret")).toBe(200);
    expect(await missing("protos/shop", "tracker")).toBe(false);
    expect(await add("protos/blog", "tracker", "NEBULA_MCP_TRACKER")).toBe(200);
    expect(await missing("protos/blog", "tracker")).toBe(true);
    expect(await add("global", "tracker", "NEBULA_MCP_TRACKER")).toBe(200);
    expect(await missing("global", "tracker")).toBe(true);

    expect(await add("global", "docs", "NEBULA_MCP_DOCS", "global-secret")).toBe(200);
    expect(await add("protos/blog", "docs", "NEBULA_MCP_DOCS")).toBe(200);
    expect(await missing("protos/blog", "docs")).toBe(false);
    // Removing the server of a Proto never takes the token of another level.
    const shop = await level("protos/shop");
    expect((await request("/api/configurations/protos/shop/mcp/tracker/remove", { method: "POST", body: { expect: shop.sha256 } })).status).toBe(200);
    expect(await missing("protos/blog", "docs")).toBe(false);
    expect(await missing("global", "tracker")).toBe(true);
  });

  it("adds marketplaces and installs, disables, updates and uninstalls plugins, warning of the Skills copied twice", async () => {
    let { plugins } = await json<{ plugins: PluginConfig }>("/api/configurations/global/plugins");
    expect(plugins.plugins.find((plugin) => plugin.id === "mattpocock-skills@mattpocock")).toMatchObject({
      duplicates: ["grilling", "tdd"],
      version: "1.3.0",
      available_version: "1.3.1",
    });
    expect(plugins.available.every((plugin) => plugin.version !== null)).toBe(true);
    const unknown = await request("/api/configurations/global/plugins/marketplaces", { method: "POST", body: { address: "nobody/nothing" } });
    expect(unknown.status).toBe(502);
    const added = await request("/api/configurations/protos/blog/plugins/marketplaces", { method: "POST", body: { address: "https://github.com/nebula-protos/acme-plugins", ref: "v3.0.0" } });
    expect(added.status).toBe(200);
    let blog = (await json<{ plugins: PluginConfig }>("/api/configurations/protos/blog/plugins")).plugins;
    expect(blog.marketplaces.find((marketplace) => marketplace.repository === "nebula-protos/acme-plugins")?.ref).toBe("v3.0.0");
    const available = blog.available.find((plugin) => plugin.marketplace === "acme-tools")!;
    expect((await request(`/api/configurations/protos/blog/plugins/${encodeURIComponent(available.id)}/install`, { method: "POST" })).status).toBe(200);
    for (const verb of ["disable", "update"]) {
      expect((await request(`/api/configurations/protos/blog/plugins/${encodeURIComponent(available.id)}/${verb}`, { method: "POST" })).status).toBe(200);
    }
    blog = (await json<{ plugins: PluginConfig }>("/api/configurations/protos/blog/plugins")).plugins;
    expect(blog.plugins.find((plugin) => plugin.id === available.id)).toMatchObject({ enabled: false });
    expect((await json<ProtosState>("/api/protos")).nursery.restartNeeded).toBe(false);
    const missing = await request("/api/configurations/global/plugins/nothing@mattpocock/install", { method: "POST" });
    expect(missing.status).toBe(502);
    // An update installs the version its marketplace offers.
    expect((await request("/api/configurations/global/plugins/mattpocock-skills@mattpocock/update", { method: "POST" })).status).toBe(200);
    plugins = (await json<{ plugins: PluginConfig }>("/api/configurations/global/plugins")).plugins;
    expect(plugins.plugins.find((plugin) => plugin.id === "mattpocock-skills@mattpocock")?.version).toBe("1.3.1");
    expect((await request("/api/configurations/global/plugins/mattpocock-skills@mattpocock/uninstall", { method: "POST" })).status).toBe(200);
    plugins = (await json<{ plugins: PluginConfig }>("/api/configurations/global/plugins")).plugins;
    expect(plugins.plugins.some((plugin) => plugin.id === "mattpocock-skills@mattpocock")).toBe(false);
    expect(plugins.available.find((plugin) => plugin.id === "mattpocock-skills@mattpocock")?.duplicates).toEqual(["grilling", "tdd"]);
    // Enough to show the search and the pages of the available plugins.
    expect(plugins.available.length).toBeGreaterThan(20);
    expect((await request("/api/configurations/global/plugins/marketplaces/mattpocock/remove", { method: "POST" })).status).toBe(200);
    plugins = (await json<{ plugins: PluginConfig }>("/api/configurations/global/plugins")).plugins;
    expect(plugins.marketplaces.some((marketplace) => marketplace.name === "mattpocock")).toBe(false);
    expect((await json<ProtosState>("/api/protos")).nursery.restartNeeded).toBe(true);
  });

  it("gives global Skills, one modified in place and one installed outside of Nebula", async () => {
    const { skills } = await json<SkillList>("/api/configurations/global/skills");
    expect(new Set(skills.map((skill) => skill.status))).toEqual(new Set(["tracked", "modified", "unmanaged"]));
    expect(skills.find((skill) => skill.status === "unmanaged")).toMatchObject({ source: null, commit: null });
  });

  it("reads a source without the network, then installs and removes its Skills", async () => {
    const { source } = await json<{ source: SkillSource }>(`/api/configurations/skills/inspect?address=${encodeURIComponent("https://github.com/mattpocock/skills")}`);
    expect(source.source).toBe("mattpocock/skills");
    expect(source.skills.map((skill) => skill.name)).toContain("diagnosing-bugs");
    const folder = await json<{ source: SkillSource }>(
      `/api/configurations/skills/inspect?address=${encodeURIComponent("https://github.com/mattpocock/skills/tree/main/skills/prototype")}`,
    );
    expect(folder.source.skills.map((skill) => skill.name)).toEqual(["prototype"]);
    // As the Skills page links a Skill: at its commit.
    const linked = await json<{ source: SkillSource }>(
      `/api/configurations/skills/inspect?address=${encodeURIComponent(`https://github.com/mattpocock/skills/tree/${source.commit.slice(0, 7)}/skills/tdd`)}`,
    );
    expect(linked.source.skills.map((skill) => skill.name)).toEqual(["tdd"]);

    const added = await request("/api/configurations/global/skills", { method: "POST", body: { address: "mattpocock/skills", skills: ["diagnosing-bugs", "prototype"] } });
    expect(added.status, await added.clone().text()).toBe(200);
    let { skills } = await json<SkillList>("/api/configurations/global/skills");
    expect(skills.find((skill) => skill.name === "prototype")).toMatchObject({ status: "tracked", source: "mattpocock/skills", commit: source.commit });

    expect((await request("/api/configurations/global/skills/prototype/remove", { method: "POST" })).status).toBe(200);
    ({ skills } = await json<SkillList>("/api/configurations/global/skills"));
    expect(skills.some((skill) => skill.name === "prototype")).toBe(false);
  });

  it("checks the newer commits of the sources on demand, then updates the Skills, asking before overwriting", async () => {
    let { skills } = await json<SkillList>("/api/configurations/global/skills");
    expect(skills.every((skill) => skill.latest === null)).toBe(true);
    ({ skills } = await json<SkillList>("/api/configurations/global/skills?check=1"));
    const grilling = skills.find((skill) => skill.name === "grilling")!;
    expect(grilling.latest).not.toBeNull();
    expect(grilling.latest).not.toBe(grilling.commit);
    expect(skills.find((skill) => skill.status === "unmanaged")?.latest).toBeNull();

    expect((await request("/api/configurations/global/skills/grilling/update", { method: "POST", body: {} })).status).toBe(200);
    const modified = await request("/api/configurations/global/skills/update", { method: "POST", body: { source: "mattpocock/skills" } });
    expect(modified.status).toBe(502);
    expect(((await modified.json()) as { error: string }).error).toMatch(/tdd was modified in place/);
    expect((await request("/api/configurations/global/skills/update", { method: "POST", body: { source: "mattpocock/skills", force: true } })).status).toBe(200);
    ({ skills } = await json<SkillList>("/api/configurations/global/skills?check=1"));
    for (const name of ["grilling", "tdd"]) {
      expect(skills.find((skill) => skill.name === name)).toMatchObject({ status: "tracked", commit: grilling.latest, latest: grilling.latest });
    }
    const unmanaged = await request("/api/configurations/global/skills/nebula-notes/update", { method: "POST", body: {} });
    expect(((await unmanaged.json()) as { error: string }).error).toMatch(/installed outside of nebula/);
    const { entries } = await json<{ entries: { action: string; result: string }[] }>("/api/activity");
    expect(entries.slice(0, 4).map((entry) => `${entry.action} ${entry.result}`)).toEqual([
      "skill-update failed",
      "skill-overwrite succeeded",
      "skill-update failed",
      "skill-update succeeded",
    ]);
  });

  it("refuses the Skills the real CLI refuses", async () => {
    const unknown = await request(`/api/configurations/skills/inspect?address=someone/private`);
    expect(unknown.status).toBe(502);
    expect(((await unknown.json()) as { error: string }).error).toMatch(/cannot read someone\/private/);
    const invalid = await request(`/api/configurations/skills/inspect?address=not-an-address`);
    expect(((await invalid.json()) as { error: string }).error).toMatch(/not an address of GitHub/);
    const twice = await request("/api/configurations/global/skills", { method: "POST", body: { address: "mattpocock/skills", skills: ["tdd"] } });
    expect(twice.status).toBe(502);
    expect(((await twice.json()) as { error: string }).error).toMatch(/already installed/);
    const flagged = await request("/api/configurations/global/skills", { method: "POST", body: { address: "nebula-protos/house-skills", skills: ["Release_Notes"] } });
    expect(((await flagged.json()) as { error: string }).error).toMatch(/lowercase letters/);
  });

  it("gives the Skills of a Proto, one not committed, and installs and removes them there alone", async () => {
    let { skills } = await json<SkillList>("/api/configurations/protos/shop/skills");
    expect(new Set(skills.map((skill) => skill.committed))).toEqual(new Set([true, false]));
    expect(skills.every((skill) => skill.level === "proto" && skill.proto === "shop")).toBe(true);
    const added = await request("/api/configurations/protos/shop/skills", { method: "POST", body: { address: "mattpocock/skills", skills: ["prototype"] } });
    expect(added.status).toBe(200);
    ({ skills } = await json<SkillList>("/api/configurations/protos/shop/skills"));
    expect(skills.find((skill) => skill.name === "prototype")).toMatchObject({ status: "tracked", committed: false });
    expect((await json<SkillList>("/api/configurations/protos/blog/skills")).skills).toEqual([]);
    expect((await json<SkillList>("/api/configurations/global/skills")).skills.some((skill) => skill.name === "prototype")).toBe(false);
    expect((await request("/api/configurations/protos/shop/skills/prototype/remove", { method: "POST" })).status).toBe(200);
    ({ skills } = await json<SkillList>("/api/configurations/protos/shop/skills"));
    expect(skills.some((skill) => skill.name === "prototype")).toBe(false);
  });

  it("refuses the same name globally and on a Proto, both ways", async () => {
    const onProto = await request("/api/configurations/protos/shop/skills", { method: "POST", body: { address: "mattpocock/skills", skills: ["grilling"] } });
    expect(onProto.status).toBe(502);
    expect(((await onProto.json()) as { error: string }).error).toMatch(/a global Skill named grilling is installed/);
    const global = await request("/api/configurations/global/skills", { method: "POST", body: { address: "nebula-protos/house-skills", skills: ["deploy-stellar"] } });
    expect(global.status).toBe(502);
    expect(((await global.json()) as { error: string }).error).toMatch(/shop has a Skill named deploy-stellar/);
    const unknown = await request("/api/configurations/protos/nope/skills");
    expect(((await unknown.json()) as { error: string }).error).toMatch(/no Proto named 'nope'/);
  });

  it("forgets the Skills of a deleted Proto", async () => {
    expect((await request("/api/protos/shop/delete", { method: "POST", body: { confirm: "shop", volumes: false } })).status).toBe(200);
    const global = await request("/api/configurations/global/skills", { method: "POST", body: { address: "nebula-protos/house-skills", skills: ["deploy-stellar"] } });
    expect(global.status).toBe(200);
  });

  it("pauses all the Pulsars", async () => {
    expect((await request("/api/pulsars/pause-all", { method: "POST" })).status).toBe(200);
    const { pulsars, paused } = await json<PulsarsState>("/api/protos/shop/pulsars");
    expect(paused).toBe(true);
    expect(pulsars.every((pulsar) => pulsar.next === null)).toBe(true);
  });

  it("lists those of the connected accounts, and installs one under another name, a failed step run again (ADR 0035)", async () => {
    const listed = await json<RepositoryList>("/api/repositories");
    const shown = (account: string, name: string) => listed.repositories.find((each) => each.account === account && each.name === name);
    expect(shown("acme-studio", "atlas")?.status).toBe("installable");
    expect(shown("acme-studio", "nebula-config")?.status).toBe("forbidden");
    expect(shown("nebula-protos", "atlas")?.status).toBe("proto");
    expect(listed.connections.filter((each) => each.error).map((each) => each.account)).toEqual(["octocat", "design-lab", "old-client", "restored-org", "side-project"]);
    const plan = async (name: string, repository: string) => (await json<{ plan: InstallPlan }>(`/api/repositories/${name}/plan?repository=${encodeURIComponent(repository)}`)).plan;
    const taken = await plan("atlas", "acme-studio/atlas");
    expect([taken.installable, taken.proto_choice, taken.proto_error]).toEqual([true, true, expect.stringContaining("already exists")]);
    expect((await plan("boutique", "acme-studio/storefront")).previews.map((preview) => [preview.subdomain, preview.after_proto])).toEqual([
      ["boutique", true],
      ["boutique-api", true],
    ]);
    const check = await request("/api/repositories/atlas/check", { method: "POST", body: { selection: {} } });
    expect(((await check.json()) as { check: SelectionCheck }).check.proto_error).toContain("already exists");
    const refused = await request("/api/repositories/atlas/install", { method: "POST", body: { password: vector.password, repository: "acme-studio/storefront" } });
    expect(refused.status).toBe(502);
    const installed = await request("/api/repositories/boutique/install", { method: "POST", body: { password: vector.password, repository: "acme-studio/storefront" } });
    const { result } = (await installed.json()) as { result: InstallResult };
    expect([result.proto, result.repository, result.complete]).toEqual(["boutique", "acme-studio/storefront", false]);
    const retried = await request("/api/repositories/boutique/install/retry", { method: "POST", body: { password: vector.password, step: "session" } });
    expect(((await retried.json()) as { result: InstallResult }).result.complete).toBe(true);
    const after = (await json<RepositoryList>("/api/repositories")).repositories.find((each) => each.name === "storefront");
    expect([after?.status, after?.proto, after?.install?.complete]).toEqual(["proto", "boutique", true]);
    expect((await plan("again", "acme-studio/storefront")).proto).toBe("boutique");
  });

  it("lists the repositories, reviews one and installs it as a Proto, a failed step run again", async () => {
    const { repositories } = await json<RepositoryList>("/api/repositories");
    const status = (name: string) => repositories.find((repository) => repository.name === name)?.status;
    expect([status("journal"), status("shop"), status("Old_Site"), status("legacy-api")]).toEqual(["installable", "proto", "invalid", "archived"]);

    const { plan } = await json<{ plan: InstallPlan }>("/api/repositories/journal/plan");
    expect(plan.installable).toBe(true);
    expect((await json<{ install: InstallResult | null }>("/api/repositories/journal/install")).install).toBeNull();
    expect(plan.hooks.length).toBeGreaterThan(0);
    expect(plan.blueprint?.check.valid).toBe(true);
    expect(plan.mcp_tokens.map((token) => token.name)).toEqual(["NEBULA_MCP_LINEAR"]);
    expect(plan.blueprint?.check.blueprint?.pulsars.map((pulsar) => pulsar.name)).toEqual(["nightly-index", "weekly-digest"]);
    // Its second Preview is suggested on the subdomain of a Preview of atlas: told, refused, then given another.
    expect(plan.previews.map((preview) => [preview.service, preview.subdomain, preview.subdomain_error !== null])).toEqual([
      ["web", "journal", false],
      ["api", "atlas", true],
    ]);
    expect(plan.memory_max).toBe("2G");
    const taken = { previews: [{ service: "web" }, { service: "api", subdomain: "atlas" }] };
    const checked = await request("/api/repositories/journal/check", { method: "POST", body: { selection: taken } });
    expect(((await checked.json()) as { check: SelectionCheck }).check.previews[0]?.subdomain_error).toContain("atlas");
    const free = { previews: [{ service: "web" }, { service: "api", subdomain: "journal-api" }], memory_max: "3G" };
    const freed = await request("/api/repositories/journal/check", { method: "POST", body: { selection: free } });
    expect(((await freed.json()) as { check: SelectionCheck }).check).toEqual({
      proto: "journal",
      proto_error: null,
      previews: [{ service: "api", subdomain: "journal-api", subdomain_error: null }],
      memory_max_error: null,
    });
    const refused = await request("/api/repositories/journal/install", { method: "POST", body: { password: vector.password, selection: { ...taken, mcp_servers: [] } } });
    expect(refused.status).toBe(502);
    const selection = { mcp_servers: ["linear"], env: { SEARCH_API_KEY: "demo-search-key" }, mcp_tokens: { NEBULA_MCP_LINEAR: "lin_demo" }, ...free, pulsars: ["nightly-index"] };
    const installed = await request("/api/repositories/journal/install", { method: "POST", body: { password: vector.password, selection } });
    expect(installed.status).toBe(200);
    expect(((await installed.json()) as { result: InstallResult }).result.complete).toBe(true);
    const { protos } = await json<{
      protos: { name: string; status: string; previews: { url: string }[]; memory: { limit: number }; privileged: boolean; privileged_request: { origin: string } | null }[];
    }>("/api/protos");
    const journal = protos.find((proto) => proto.name === "journal")!;
    expect(journal.status).toBe("running");
    expect(journal.previews.map((preview) => preview.url)).toEqual(["https://journal.example.com", "https://journal-api.example.com"]);
    expect(journal.memory.limit).toBe(3 * 2 ** 30);
    const { env } = await json<{ env: { variables: { name: string }[] } }>("/api/protos/journal/env");
    expect(env.variables.map((variable) => variable.name)).toEqual(["SEARCH_API_KEY", "SESSION_SECRET", "PORT"]);
    const { mcp } = await json<{ mcp: { servers: { name: string; missing: boolean }[] } }>("/api/configurations/protos/journal/mcp");
    expect(mcp.servers.find((server) => server.name === "linear")?.missing).toBe(false);
    // Its Pulsars created, paused unless ticked; its request for a Privileged Proto waiting, never granted.
    const { pulsars } = await json<PulsarsState>("/api/protos/journal/pulsars");
    expect(pulsars.map((pulsar) => [pulsar.name, pulsar.enabled])).toEqual([["nightly-index", true], ["weekly-digest", false]]);
    expect([journal.privileged, journal.privileged_request?.origin]).toEqual([false, "blueprint"]);

    // An invalid Blueprint: explained, and the Proto installed bare once its step is run again without it.
    const { plan: recipes } = await json<{ plan: InstallPlan }>("/api/repositories/recipes/plan");
    expect(recipes.blueprint?.check.valid).toBe(false);
    const invalid = await request("/api/repositories/recipes/install", { method: "POST", body: { password: vector.password } });
    const invalidResult = ((await invalid.json()) as { result: InstallResult }).result;
    expect(invalidResult.steps.find((step) => step.name === "env")?.error).toContain('{"blueprint": false}');
    const bare = await request("/api/repositories/recipes/install/retry", { method: "POST", body: { password: vector.password, step: "env", selection: { blueprint: false } } });
    expect(((await bare.json()) as { result: InstallResult }).result.complete).toBe(true);

    const failed = await request("/api/repositories/kanban/install", { method: "POST", body: { password: vector.password } });
    const { result } = (await failed.json()) as { result: InstallResult };
    expect(result.steps.find((step) => step.name === "session")?.status).toBe("failed");
    // Followed by the review screen as saved after each step (ticket #208).
    expect((await json<{ install: InstallResult | null }>("/api/repositories/kanban/install")).install).toEqual(result);
    const retried = await request("/api/repositories/kanban/install/retry", { method: "POST", body: { password: vector.password, step: "session" } });
    expect(((await retried.json()) as { result: InstallResult }).result.complete).toBe(true);
    const after = await json<RepositoryList>("/api/repositories");
    expect(after.repositories.find((repository) => repository.name === "kanban")?.status).toBe("proto");
  });
});

describe("the GitHub connections of the demo", () => {
  const list = async () => (await json<GithubConnections>("/api/github/connections")).connections;

  it("show the organization managed with its Protos, every state, one open to every repository and one GitHub cannot be read for", async () => {
    const connections = await list();
    expect(connections.filter((each) => each.managed)).toHaveLength(1);
    expect(new Set(connections.map((each) => each.state))).toEqual(new Set(CONNECTION_STATES));
    expect(new Set(connections.map((each) => each.kind))).toEqual(new Set(["organization", "user"]));
    expect(connections.find((each) => each.managed)!.protos).toContain("shop");
    expect(connections.some(opensEveryRepository)).toBe(true);
    await request("/api/github/connections/refresh", { method: "POST" });
    expect(new Set((await list()).map((each) => each.state))).toEqual(new Set(CONNECTION_STATES));
    expect((await list()).some((each) => each.error !== null && each.state === "active")).toBe(true);
  });

  it("connect an account from the page to the installation, without GitHub", async () => {
    const body = { password: vector.password, account: "new-org", kind: "organization", level: "full", createRepositories: true };
    const started = await request("/api/github/connections", { method: "POST", body });
    expect(started.status).toBe(200);
    const { page } = (await started.json()) as { page: string };
    const form = await request(page);
    expect(form.headers.get("Content-Security-Policy")).toContain("form-action 'self'");
    const state = /action="\/github\/demo\?state=([^"]+)"/.exec(await form.text())![1]!;
    expect((await request("/api/github/connections/return", { method: "POST", body: { code: "demo", state } })).status).toBe(200);
    expect((await list()).find((each) => each.account === "new-org")).toMatchObject({ state: "pending-install", level: "full" });
    const made = (await list()).find((each) => each.account === "new-org")!;
    expect(made.install_url).toBe(`${DEMO_INSTALL}?id=${made.id}`);
    updateDemoState(process.env.NEBULA_DEMO_STATE!, (state) => installConnection(state, made.id));
    expect((await list()).find((each) => each.account === "new-org")).toMatchObject({ state: "active" });
    expect((await request("/api/github/connections", { method: "POST", body })).status).toBe(502);
  });

  const gone = async () => (await json<GithubConnections>("/api/github/connections")).disconnected!;
  const post = (id: string, verb: string, body: object) => request(`/api/github/connections/${id}/${verb}`, { method: "POST", body: { password: vector.password, ...body } });
  const id = async (account: string) => (await list()).find((each) => each.account === account)!.id;

  it("disconnect an account, and forget one GitHub cannot be told of", async () => {
    expect((await gone()).map((each) => each.account)).toEqual(["former-client"]);
    expect((await post(await id("acme-studio"), "disconnect", { forget: false })).status).toBe(200);
    const refused = await post(await id("design-lab"), "disconnect", { forget: false });
    expect(await refused.json()).toMatchObject({ notUninstalled: true });
    expect((await post(await id("design-lab"), "disconnect", { forget: true })).status).toBe(200);
    expect((await post("organization", "disconnect", { forget: true })).status).toBe(502);
    expect((await list()).map((each) => each.account)).not.toContain("design-lab");
  });

  it("connect an account again under its id, by a key of its App", async () => {
    const former = (await gone())[0]!;
    expect((await post(former.id, "reconnect", { key: "nothing" })).status).toBe(502);
    expect((await post(former.id, "reconnect", { key: "-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY-----" })).status).toBe(200);
    expect((await list()).find((each) => each.id === former.id)).toMatchObject({ account: "former-client", state: "pending-install" });
  });

  it("connect an account again under its id, by a new App", async () => {
    const restored = await id("restored-org");
    const { page } = (await (await post(restored, "reconnect", { level: "read", createRepositories: false })).json()) as { page: string };
    const state = /action="\/github\/demo\?state=([^"]+)"/.exec(await (await request(page)).text())![1]!;
    expect((await request("/api/github/connections/return", { method: "POST", body: { code: "demo", state } })).status).toBe(200);
    expect((await list()).find((each) => each.id === restored)).toMatchObject({ state: "pending-install", level: "read" });
  });
});

describe("the demo at its first launch", () => {
  const first = () => {
    const previous = process.env.NEBULA_DEMO_FIRST_LAUNCH;
    process.env.NEBULA_DEMO_FIRST_LAUNCH = "1";
    try {
      return seed(Date.now());
    } finally {
      if (previous === undefined) delete process.env.NEBULA_DEMO_FIRST_LAUNCH;
      else process.env.NEBULA_DEMO_FIRST_LAUNCH = previous;
    }
  };
  const run = (state: ReturnType<typeof seed>, ...args: string[]) => {
    const previous = process.env.NEBULA_DEMO_FIRST_LAUNCH;
    process.env.NEBULA_DEMO_FIRST_LAUNCH = "1";
    try {
      return runDemoCommand(state, args, Date.now());
    } finally {
      if (previous === undefined) delete process.env.NEBULA_DEMO_FIRST_LAUNCH;
      else process.env.NEBULA_DEMO_FIRST_LAUNCH = previous;
    }
  };

  it("connects nothing: the Inbox asks for the organization of the Protos, and a Proto is local until it is connected", () => {
    const state = first();
    const { connections } = JSON.parse(run(state, "github", "connection", "list", "--json")) as GithubConnections;
    expect(connections).toEqual([]);
    expect(readInbox({ now: Date.now(), sample: null, listening: null, protos: [], pulsars: null, guests: null, connections, disconnected: [] })).toEqual([
      { kind: "github-organization", id: "github-organization", since: null },
    ]);
    expect(() => run(state, "proto", "create", "--", "journal")).toThrow(/not connected yet.*--local/);
    run(state, "proto", "create", "--local", "--", "journal");
    expect(state.protos.find((proto) => proto.name === "journal")).toMatchObject({ github: null });
  });

  it("connects the organization of the Protos by the path of any connection, a single one, never disconnected", () => {
    const state = first();
    const start = JSON.parse(run(state, "github", "connection", "start", "--json", "--kind=organization", "--level=read", "--organization", "--", "my-protos")) as { id: string };
    const made = JSON.parse(runDemoCommand(state, ["github", "connection", "complete", "--json", "--", start.id], Date.now(), "demo")) as { id: string };
    expect(made).toMatchObject({ id: "organization", managed: true, state: "pending-install" });
    expect(() => run(state, "github", "connection", "start", "--json", "--kind=organization", "--organization", "--", "other")).toThrow(/connected already/);
    expect(() => run(state, "github", "connection", "disconnect", "--json", "--", "organization")).toThrow(/never disconnected/);
    installConnection(state, "organization");
    const { connections } = JSON.parse(run(state, "github", "connection", "list", "--json")) as GithubConnections;
    expect(connections).toMatchObject([{ id: "organization", account: "my-protos", managed: true, level: "full", create_repositories: true, state: "active", creation_refusal: null }]);
    run(state, "proto", "create", "--", "journal");
    expect(state.protos.find((proto) => proto.name === "journal")).toMatchObject({ github: "https://github.com/my-protos/journal" });
  });
});

describe("the Activity of the demo", () => {
  it("fills the calendar over the 90 days kept, with refusals, and the journal with pages to load", () => {
    const now = Date.now();
    const journal = openActivityStore(":memory:");
    for (const entry of pastActivity(now)) journal.record(entry);
    const { days } = journal.days(now, "Europe/Paris");
    expect(days.length).toBeGreaterThan(80);
    expect(days.filter((day) => day.refusals > 0).length).toBeGreaterThan(3);
    expect(journal.page(now, { order: "newest", after: null, limit: 30 }).next).not.toBeNull();
    journal.close();
  });
});

describe("the installation of the demo, followed step by step (ticket #208)", () => {
  it("shows its steps end one after the other, each a moment after the last, then waits as long before its result", () => {
    const now = Date.UTC(2026, 9, 24, 12);
    const state = seed(now);
    const result = runDemoInstall(state, now);
    expect(result.complete).toBe(true);
    expect(installDuration(state, "journal", 100)).toBe(result.steps.length * 100);
    expect(installProgress(state, "journal", now, 100)?.steps.every((step) => step.status === "pending")).toBe(true);
    const third = installProgress(state, "journal", now + 250, 100)!;
    expect(third.steps.map((step) => step.status).slice(0, 4)).toEqual(["done", "done", "pending", "pending"]);
    expect(third.complete).toBe(false);
    expect(installProgress(state, "journal", now + 5000, 100)).toEqual(result);
    expect(installProgress(state, "journal", now, 0)).toEqual(result);
    expect(installProgress(state, "atlas", now, 100)).toBeNull();
  });
});

/** Installs journal in a state of the demo, with what its review needs, as the demo CLI would. */
function runDemoInstall(state: ReturnType<typeof seed>, now: number): InstallResult {
  const selection = { env: { SEARCH_API_KEY: "demo-search-key" }, previews: [{ service: "web" }, { service: "api", subdomain: "journal-api" }] };
  return JSON.parse(runDemoCommand(state, ["proto", "install", "--accept", "--json", "--", "journal"], now, JSON.stringify(selection))) as InstallResult;
}
