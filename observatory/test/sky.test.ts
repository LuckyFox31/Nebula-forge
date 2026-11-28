import { describe, expect, it } from "vitest";
import type { Guest } from "../shared/guests.ts";
import type { DisconnectedAccount, GithubConnection } from "../shared/github.ts";
import type { GithubLoss, Proto, ProtoMemory } from "../shared/protos.ts";
import type { PulsarsOverview, PulseStatus, PulseSummary, RecentPulsar } from "../shared/pulsars.ts";
import type { Sample, ServerMetrics } from "../shared/metrics.ts";
import { failureStreak, nextPulse, pausedPulses, readHeadline, readInbox, readSky, SKY_STATES, type SkySnapshot, type SkyState } from "../src/lib/sky.ts";

// The Inbox of the sky (spec #195): each kind of item, their order, the thresholds, and an item that
// leaves with its cause. Then the headline (#201): a snapshot for each state, their order of gravity
// when situations add up, the thresholds just below and just above. The snapshots are built by hand:
// the module reads nothing else.

const NOW = Date.parse("2026-10-24T21:42:00Z");
const MINUTE = 60_000;
const GIB = 2 ** 30;

function memory(fields: Partial<ProtoMemory> = {}): ProtoMemory {
  return { limit: 2 * GIB, custom: true, default: 4 * GIB, used: 0.5 * GIB, oom_kills: 0, ...fields };
}

function proto(name: string, fields: Partial<Proto> = {}): Proto {
  return {
    name,
    path: `/home/dev/protos/${name}`,
    status: "running",
    services: [{ name: "web", state: "running", health: null }],
    error: null,
    previews: [],
    session: "active",
    github: null,
    codeServerUrl: `https://code.example.com/${name}/`,
    code_server: "stopped",
    privileged: false,
    privileged_request: null,
    memory: memory(),
    restartNeeded: false,
    ...fields,
  };
}

let pulseCount = 0;
function pulse(status: PulseStatus, minutesAgo: number, fields: Partial<PulseSummary> = {}): PulseSummary {
  return {
    id: `atlas.health.${++pulseCount}`,
    proto: "atlas",
    pulsar: "health",
    kind: "shell",
    status,
    reason: status === "skipped" ? "all the Pulsars were paused" : null,
    started: new Date(NOW - minutesAgo * MINUTE).toISOString(),
    duration: 12,
    exit_code: status === "success" ? 0 : status === "failure" ? 1 : null,
    turns: null,
    pull_request: null,
    clone: null,
    ...fields,
  };
}

function pulsar(recent: PulseSummary[], fields: Partial<RecentPulsar> = {}): RecentPulsar {
  return {
    proto: "atlas",
    name: "health",
    kind: "shell",
    command: "./check.sh",
    schedule: "*-*-* *:15:00",
    modify: false,
    timeout: 5,
    enabled: true,
    next: null,
    lastPulse: recent[0] ?? null,
    recent,
    ...fields,
  };
}

function pulsars(list: RecentPulsar[], paused = false): PulsarsOverview {
  return { pulsars: list, paused };
}

/** The organization of the Protos, connected (ADR 0038): a snapshot has it, unless a test says otherwise. */
const ORGANIZATION = connection("organization", { managed: true, level: "full", create_repositories: true });

function snapshot(fields: Partial<SkySnapshot> = {}): SkySnapshot {
  const shot = { now: NOW, sample: null, listening: NOW - 30 * MINUTE, protos: [], pulsars: pulsars([]), guests: [], disconnected: [], connections: [ORGANIZATION], ...fields };
  // The connections a test gives keep the organization of the Protos, unless they have one.
  if (fields.connections && !fields.connections.some((each) => each.managed)) shot.connections = [ORGANIZATION, ...fields.connections];
  return shot;
}

function connection(id: string, fields: Partial<GithubConnection> = {}): GithubConnection {
  return {
    id, account: `${id}-account`, account_id: 1, kind: "organization", managed: false, state: "active", level: "contribute", create_repositories: false, creation_refusal: null,
    app: { id: 7, slug: "nebula" }, permissions: { contents: "write", metadata: "read" }, repository_selection: "selected", connected_at: null, read_at: "2026-10-24T21:40:00Z",
    error: null, protos: [], install_url: null, manage_url: `https://github.com/${id}`, settings_url: null, permissions_url: null, delete_url: null,
    ...fields,
  };
}

function linked(name: string, connection: string, cause: GithubLoss | null, fields: Partial<NonNullable<Proto["github_access"]>> = {}): Proto {
  return proto(name, {
    github_access: {
      connection, account: `${connection}-account`, repository: `${connection}/${name}`, state: cause ? "lost" : "active", cause, reason: null,
      since: null, read_at: null, error: null, origin_outdated: false, ...fields,
    },
  });
}

const kinds = (shot: SkySnapshot) => readInbox(shot).map((item) => item.id);

describe("Inbox", () => {
  it("is empty when nothing waits, and while nothing is read yet", () => {
    expect(readInbox(snapshot({ protos: [proto("shop")] }))).toEqual([]);
    expect(readInbox(snapshot({ protos: null, pulsars: null, guests: null, connections: null }))).toEqual([]);
    expect(readSky(snapshot()).inbox).toEqual([]);
  });

  it("lists a request for a Privileged Proto, with its reason, its origin and since when", () => {
    const request = { reason: "tiles needs Docker in Docker", origin: "session" as const, at: "2026-10-24T21:30:00Z" };
    expect(readInbox(snapshot({ protos: [proto("atlas", { privileged_request: request })] }))).toEqual([
      { kind: "privilege-request", id: "privilege-request:atlas", since: Date.parse(request.at), proto: "atlas", request },
    ]);
  });

  it("lists a Proto from 90 % of its ceiling on, not just below", () => {
    const at = (used: number) => readInbox(snapshot({ protos: [proto("notes", { memory: memory({ used, limit: 2 * GIB }) })] }));
    expect(at(0.9 * 2 * GIB - 1)).toEqual([]);
    expect(at(0.9 * 2 * GIB)).toEqual([{ kind: "memory-near", id: "memory-near:notes", since: null, proto: "notes", used: 0.9 * 2 * GIB, limit: 2 * GIB }]);
    expect(at(0.95 * 2 * GIB)).toHaveLength(1);
    // Nothing runs, or no ceiling known: nothing to tell.
    expect(readInbox(snapshot({ protos: [proto("notes", { memory: memory({ used: null }) })] }))).toEqual([]);
    expect(readInbox(snapshot({ protos: [proto("notes", { memory: memory({ limit: null, used: 9 * GIB }) })] }))).toEqual([]);
    expect(readInbox(snapshot({ protos: [proto("notes", { memory: null })] }))).toEqual([]);
  });

  it("lists a Proto whose containers its ceiling killed in the last 24 hours, near it or not", () => {
    expect(readInbox(snapshot({ protos: [proto("atlas", { memory: memory({ oom_kills: 3, used: 0.4 * GIB }) })] }))).toEqual([
      { kind: "memory-killed", id: "memory-killed:atlas", since: null, proto: "atlas", kills: 3, used: 0.4 * GIB, limit: 2 * GIB },
    ]);
    // Killed and still near: both, each with its own action.
    expect(kinds(snapshot({ protos: [proto("atlas", { memory: memory({ oom_kills: 1, used: 1.9 * GIB }) })] }))).toEqual([
      "memory-killed:atlas",
      "memory-near:atlas",
    ]);
  });

  it("lists a Pulsar from 3 failures in a row on, with its last failed Pulse", () => {
    const last = pulse("failure", 10);
    const shot = snapshot({ pulsars: pulsars([pulsar([last, pulse("timeout", 70), pulse("failure", 130), pulse("success", 190)])]) });
    expect(readInbox(shot)).toEqual([
      { kind: "pulsar-failing", id: "pulsar-failing:atlas.health", since: Date.parse(last.started), proto: "atlas", pulsar: "health", failures: 3, last },
    ]);
    // Two only, the third broken by a success: nothing.
    expect(readInbox(snapshot({ pulsars: pulsars([pulsar([pulse("failure", 10), pulse("failure", 70), pulse("success", 130), pulse("failure", 190)])]) }))).toEqual([]);
  });

  it("ignores a skipped Pulse in a series of failures: it neither counts nor breaks it", () => {
    const series = [pulse("failure", 10), pulse("skipped", 70), pulse("failure", 130), pulse("failure", 190), pulse("success", 250)];
    const [item] = readInbox(snapshot({ pulsars: pulsars([pulsar(series)]) }));
    expect(item).toMatchObject({ kind: "pulsar-failing", failures: 3, last: series[0] });
    // Skipped Pulses alone are no failures; nor is a quota of Claude.
    expect(failureStreak([pulse("skipped", 10), pulse("skipped", 70), pulse("skipped", 130)])).toEqual({ failures: 0, last: null });
    expect(failureStreak([pulse("quota", 10), pulse("failure", 70), pulse("failure", 130)]).failures).toBe(2);
  });

  it("lists a Guest whose access ended while still listed on Protos, and only them", () => {
    const ended: Guest = { email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-24T19:42:00Z" };
    const guests: Guest[] = [
      ended,
      { email: "alice@client.example", protos: ["shop"], expiresAt: "2026-10-30T00:00:00Z" },
      { email: "bob@studio.example", protos: ["shop"], expiresAt: null },
      { email: "dan@agency.example", protos: [], expiresAt: "2026-10-01T00:00:00Z" },
    ];
    expect(readInbox(snapshot({ guests }))).toEqual([{ kind: "guest-lost", id: "guest-lost:carol@friends.example", since: Date.parse(ended.expiresAt!), guest: ended }]);
  });

  it("lists a new version of Nebula, the least serious, and drops it once installed", () => {
    const available = { version: "1.3.0", major: false, prerelease: false, url: "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v1.3.0", checkedAt: null };
    expect(readInbox(snapshot({ available }))).toEqual([{ kind: "version-available", id: "version-available:1.3.0", since: null, available }]);
    const guests: Guest[] = [{ email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-24T19:42:00Z" }];
    expect(kinds(snapshot({ available, guests }))).toEqual(["guest-lost:carol@friends.example", "version-available:1.3.0"]);
    expect(readInbox(snapshot({ available: null }))).toEqual([]);
    expect(readInbox(snapshot())).toEqual([]);
    expect(readHeadline(snapshot({ listening: null, protos: [proto("shop")], available }))).toMatchObject({
      state: "calm",
      kinds: [{ kind: "version-available", count: 1 }],
    });
  });

  it("lists the organization of the Protos to connect once the connections are read without it, and drops it once connected", () => {
    const missing = snapshot({ protos: [proto("shop")], connections: [] });
    missing.connections = [connection("acme")];
    expect(readInbox(missing)).toEqual([{ kind: "github-organization", id: "github-organization", since: null }]);
    // Before the connections are read, or when they cannot be: nothing invented.
    expect(readInbox({ ...missing, connections: null })).toEqual([]);
    expect(readInbox(snapshot({ protos: [proto("shop")] }))).toEqual([]);
    // An action of the owner waits: the sky is calm, and says it.
    expect(readHeadline({ ...missing, listening: null })).toMatchObject({ state: "calm", kinds: [{ kind: "github-organization", count: 1 }] });
    // More serious than a connection out of reach.
    missing.connections.push(connection("restored", { state: "needs-key" }));
    expect(kinds(missing)).toEqual(["github-organization", "github-connection:restored"]);
  });

  it("reminds the backups then the alerts not set up, without changing the weather, and drops each once set up", () => {
    const available = { version: "1.3.0", major: false, prerelease: false, url: "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v1.3.0", checkedAt: null };
    const guests: Guest[] = [{ email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-24T19:42:00Z" }];
    const shot = snapshot({ listening: null, protos: [proto("shop")], base: { backups: false, alerts: false }, available, guests });
    expect(kinds(shot)).toEqual(["guest-lost:carol@friends.example", "backups-missing", "alerts-missing", "version-available:1.3.0"]);
    expect(readInbox({ ...shot, guests: [], available: null })).toEqual([
      { kind: "backups-missing", id: "backups-missing", since: null },
      { kind: "alerts-missing", id: "alerts-missing", since: null },
    ]);
    expect(kinds({ ...shot, base: { backups: true, alerts: false } })).not.toContain("backups-missing");
    expect(kinds({ ...shot, base: { backups: false, alerts: true } })).not.toContain("alerts-missing");
    // The Forge does not say (an installation of before it), or not read yet: nothing reminded.
    expect(kinds({ ...shot, base: null })).toEqual(["guest-lost:carol@friends.example", "version-available:1.3.0"]);
    expect(kinds({ ...shot, base: undefined })).toEqual(["guest-lost:carol@friends.example", "version-available:1.3.0"]);
    // A choice of the owner at the installation never keeps the sky calm: it stays clear, and the rest is counted alone.
    expect(readHeadline({ ...shot, guests: [], available: null })).toMatchObject({ state: "clear" });
    expect(readHeadline(shot)).toEqual({
      state: "calm",
      count: 2,
      kinds: [
        { kind: "guest-lost", count: 1 },
        { kind: "version-available", count: 1 },
      ],
    });
  });

  it("lists a Recovery Kit to make again, before a new version, and drops it once made", () => {
    const stale = { configChangedAt: "2026-10-24T08:00:00Z", exportedAt: "2026-10-01T09:00:00Z", stale: true };
    expect(readInbox(snapshot({ recoveryKit: stale }))).toEqual([
      { kind: "recovery-kit", id: "recovery-kit:2026-10-24T08:00:00Z", since: Date.parse("2026-10-24T08:00:00Z"), exportedAt: "2026-10-01T09:00:00Z" },
    ]);
    const never = { configChangedAt: "2026-10-24T08:00:00Z", exportedAt: null, stale: true };
    expect(readInbox(snapshot({ recoveryKit: never }))).toMatchObject([{ kind: "recovery-kit", exportedAt: null }]);
    const available = { version: "1.3.0", major: false, prerelease: false, url: "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v1.3.0", checkedAt: null };
    const guests: Guest[] = [{ email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-24T19:42:00Z" }];
    expect(kinds(snapshot({ recoveryKit: stale, available, guests }))).toEqual([
      "guest-lost:carol@friends.example",
      "recovery-kit:2026-10-24T08:00:00Z",
      "version-available:1.3.0",
    ]);
    expect(readInbox(snapshot({ recoveryKit: { ...stale, stale: false } }))).toEqual([]);
    expect(readInbox(snapshot({ recoveryKit: null }))).toEqual([]);
    expect(readHeadline(snapshot({ listening: null, protos: [proto("shop")], recoveryKit: stale }))).toMatchObject({
      state: "calm",
      kinds: [{ kind: "recovery-kit", count: 1 }],
    });
  });

  it("asks for a Recovery Kit after the backups and the alerts not set up, and only it keeps the sky calm", () => {
    const stale = { configChangedAt: "2026-10-24T08:00:00Z", exportedAt: null, stale: true };
    const available = { version: "1.3.0", major: false, prerelease: false, url: "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v1.3.0", checkedAt: null };
    const shot = snapshot({ listening: null, protos: [proto("shop")], base: { backups: false, alerts: false }, recoveryKit: stale, available });
    expect(kinds(shot)).toEqual(["backups-missing", "alerts-missing", "recovery-kit:2026-10-24T08:00:00Z", "version-available:1.3.0"]);
    expect(readHeadline({ ...shot, available: null })).toMatchObject({ state: "calm", count: 1, kinds: [{ kind: "recovery-kit", count: 1 }] });
  });

  it("lists a connection to connect again, and one out of reach on which a Proto depends, once for all its Protos", () => {
    const shot = snapshot({
      connections: [
        connection("restored", { state: "needs-key" }),
        connection("acme", { state: "suspended", protos: ["atlas", "blog"] }),
        connection("idle", { state: "suspended" }),
        connection("removed", { state: "missing", protos: ["notes"] }),
        connection("unused", { state: "missing" }),
        connection("again", { state: "pending-install", permissions: null, protos: ["shop"] }),
        connection("new", { state: "pending-install", permissions: null }),
        connection("blind", { permissions: { metadata: "read" }, protos: ["sketch"] }),
        connection("fine", { protos: ["first-light"] }),
      ],
      protos: [linked("atlas", "acme", "suspended"), linked("blog", "acme", "suspended"), linked("notes", "removed", "missing"), linked("shop", "again", "missing"), linked("sketch", "blind", "permissions"), linked("first-light", "fine", null)],
    });
    expect(readInbox(shot).map((item) => item.kind === "github-connection" && [item.connection, item.cause, item.protos])).toEqual([
      ["acme", "suspended", ["atlas", "blog"]],
      ["again", "missing", ["shop"]],
      ["blind", "permissions", ["sketch"]],
      ["removed", "missing", ["notes"]],
      ["restored", "needs-key", []],
    ]);
  });

  it("lists a connection Nebula no longer knows, from its Protos, and never twice what its connection says", () => {
    const shot = snapshot({
      connections: [connection("acme", { state: "suspended", protos: ["shop"] })],
      // The loss of a repository, or of a connection, read before that of the connection.
      protos: [linked("atlas", "ghost", "unknown-connection", { account: null }), linked("blog", "ghost", "unknown-connection", { account: null }), linked("shop", "acme", "repository"), linked("notes", "acme", "unknown-connection")],
    });
    expect(readInbox(shot)).toMatchObject([
      { id: "github-connection:acme", protos: ["shop"] },
      { id: "github-connection:ghost", account: "ghost", protos: ["atlas", "blog"] },
    ]);
  });

  it("lists a Proto that lost its own repository, with where to grant it again", () => {
    const since = "2026-10-24T18:00:00Z";
    const shot = snapshot({
      connections: [connection("acme", { protos: ["atlas", "blog", "shop"] })],
      protos: [linked("atlas", "acme", "repository", { since }), linked("blog", "acme", "transferred"), linked("shop", "acme", "forbidden")],
    });
    expect(readInbox(shot)).toEqual([
      { kind: "github-repository", id: "github-repository:atlas", since: Date.parse(since), proto: "atlas", account: "acme-account", cause: "repository", manageUrl: "https://github.com/acme" },
      { kind: "github-repository", id: "github-repository:blog", since: null, proto: "blog", account: "acme-account", cause: "transferred", manageUrl: null },
      { kind: "github-repository", id: "github-repository:shop", since: null, proto: "shop", account: "acme-account", cause: "forbidden", manageUrl: null },
    ]);
    // Granted again.
    expect(readInbox({ ...shot, protos: [linked("atlas", "acme", null)] })).toEqual([]);
  });

  it("lists an account the owner disconnected while a Proto depends on it, once for all its Protos", () => {
    const gone = (id: string, protos: string[]): DisconnectedAccount => ({
      id, account: `${id}-account`, account_id: 7, kind: "organization", level: "contribute", create_repositories: false,
      app: { id: 1, slug: "nebula-gone" }, disconnected_at: "2026-10-24T18:00:00Z", uninstalled: true, protos,
      settings_url: "https://github.com/gone", delete_url: "https://github.com/gone/advanced",
    });
    const protos = [linked("notes", "gone", "disconnected"), linked("sketch", "gone", "disconnected")];
    const shot = snapshot({ protos, disconnected: [gone("gone", ["notes", "sketch"]), gone("unused", [])] });
    expect(readInbox(shot)).toEqual([
      { kind: "github-connection", id: "github-connection:gone", since: Date.parse("2026-10-24T18:00:00Z"), connection: "gone", account: "gone-account", managed: false, cause: "disconnected", protos: ["notes", "sketch"], error: null },
    ]);
    expect(readHeadline({ ...shot, listening: null })).toMatchObject({ state: "calm", kinds: [{ kind: "github-connection", count: 1 }] });
    // Connected again, or without a Proto that depends on it any more.
    expect(readInbox({ ...shot, protos: [linked("notes", "gone", null)], disconnected: [], connections: [ORGANIZATION, connection("gone", { protos: ["notes"] })] })).toEqual([]);
    expect(readInbox({ ...shot, protos: [], disconnected: [gone("gone", [])] })).toEqual([]);
  });

  it("lists nothing of an outage of GitHub, nor of a renamed repository", () => {
    const error = "GitHub does not answer: timed out";
    const shot = snapshot({
      connections: [connection("acme", { protos: ["atlas"], error }), connection("organization", { managed: true, state: null, permissions: null, protos: ["blog"], error })],
      protos: [linked("atlas", "acme", null, { error }), linked("blog", "organization", null, { state: null, error }), linked("shop", "acme", null, { origin_outdated: true })],
    });
    expect(readInbox(shot)).toEqual([]);
    // A loss known before the outage stays, and says it is the last known state.
    expect(readInbox({ ...shot, connections: [ORGANIZATION, connection("acme", { state: "suspended", protos: ["atlas"], error })] })).toMatchObject([{ cause: "suspended", error }]);
  });

  it("sorts from the most serious kind to the least, then the fuller Proto, then the oldest", () => {
    const shot = snapshot({
      protos: [
        proto("blog", { memory: memory({ used: 1.85 * GIB }) }),
        proto("notes", { memory: memory({ used: 1.95 * GIB }) }),
        proto("atlas", {
          memory: memory({ oom_kills: 2, used: 0.2 * GIB }),
          privileged_request: { reason: "host network", origin: "nursery", at: "2026-10-24T21:00:00Z" },
        }),
        proto("shop", { privileged_request: { reason: "docker.sock", origin: "cli", at: "2026-10-24T20:00:00Z" } }),
      ],
      pulsars: pulsars([pulsar([pulse("failure", 5), pulse("failure", 65), pulse("failure", 125)])]),
      guests: [{ email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-24T19:42:00Z" }],
      connections: [connection("acme", { state: "needs-key" }), connection("fine")],
    });
    shot.protos!.push(linked("sketch", "fine", "repository"));
    expect(kinds(shot)).toEqual([
      "memory-killed:atlas",
      "privilege-request:shop",
      "privilege-request:atlas",
      "memory-near:notes",
      "memory-near:blog",
      "github-connection:acme",
      "github-repository:sketch",
      "pulsar-failing:atlas.health",
      "guest-lost:carol@friends.example",
    ]);
  });

  it("drops an item as soon as its cause is gone, with nothing kept", () => {
    const request = { reason: "host network", origin: "session" as const, at: "2026-10-24T21:00:00Z" };
    const before = snapshot({
      protos: [proto("atlas", { privileged_request: request, memory: memory({ used: 1.9 * GIB, oom_kills: 1 }) })],
      pulsars: pulsars([pulsar([pulse("failure", 5), pulse("failure", 65), pulse("failure", 125)])]),
      guests: [{ email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-24T19:42:00Z" }],
    });
    expect(readInbox(before)).toHaveLength(5);
    const after = snapshot({
      // The request decided, the ceiling raised, the kills older than 24 hours.
      protos: [proto("atlas", { memory: memory({ used: 1.9 * GIB, limit: 4 * GIB }) })],
      // The Pulsar passed again.
      pulsars: pulsars([pulsar([pulse("success", 1), pulse("failure", 5), pulse("failure", 65), pulse("failure", 125)])]),
      // The access extended.
      guests: [{ email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-31T19:42:00Z" }],
    });
    expect(readInbox(after)).toEqual([]);
    // Or removed from its Protos.
    expect(readInbox(snapshot({ guests: [{ email: "carol@friends.example", protos: [], expiresAt: "2026-10-24T19:42:00Z" }] }))).toEqual([]);
  });

  it("counts the end of an access from the time of the snapshot", () => {
    const guest: Guest = { email: "dan@agency.example", protos: ["first-light"], expiresAt: new Date(NOW + MINUTE).toISOString() };
    expect(readInbox(snapshot({ guests: [guest] }))).toEqual([]);
    expect(kinds(snapshot({ guests: [guest], now: NOW + 2 * MINUTE }))).toEqual(["guest-lost:dan@agency.example"]);
  });
});

const GB = 1e9;

/** A server of 8 cores, 16 GB and 240 GB, quiet unless told otherwise. */
function server(fields: Partial<ServerMetrics> = {}): ServerMetrics {
  return {
    cpu: 0.2,
    memoryUsed: 7 * GB,
    memoryTotal: 16 * GB,
    diskUsed: 90 * GB,
    diskTotal: 240 * GB,
    networkReceived: 1e6,
    networkSent: 2e5,
    ...fields,
  };
}

function sample(fields: Partial<Sample> = {}): Sample {
  return { at: NOW - 30_000, server: server(), protos: [], error: null, uptime: 12 * 86_400, ...fields };
}

/** A calm Nebula: a fresh sample, two Protos that run, nothing waiting. */
function calm(fields: Partial<SkySnapshot> = {}): SkySnapshot {
  return snapshot({ sample: sample(), protos: [proto("shop"), proto("blog")], ...fields });
}

const state = (shot: SkySnapshot) => readHeadline(shot)?.state ?? null;

/**
 * Every cause at once, but those of the states given: the most serious left must win. Dawn (no Proto)
 * and night (none running) cannot hold with a broken Proto: the Protos of the snapshot are the cause of
 * the most serious of the three that is left. The Inbox waits on a Guest, which needs no Proto.
 */
function everything(without: SkyState[] = []): SkySnapshot {
  const has = (sky: SkyState) => !without.includes(sky);
  const memoryUsed = has("heavy") ? 0.9 * 16 * GB : 7 * GB;
  const diskUsed = has("storm") ? 0.97 * 240 * GB : 90 * GB;
  const broken = proto("atlas", {
    status: "partial",
    services: [
      { name: "api", state: "running", health: null },
      { name: "tiles", state: "exited", health: null },
    ],
  });
  const asleep = proto("atlas", { status: "stopped", services: [{ name: "api", state: "exited", health: null }] });
  return snapshot({
    sample: has("signal-lost") ? sample({ error: "Cannot connect to the Docker daemon" }) : sample({ server: server({ memoryUsed, diskUsed }) }),
    protos: has("turbulence") ? [broken] : has("dawn") ? [] : has("night") ? [asleep] : [proto("atlas")],
    pulsars: pulsars([], has("on-hold")),
    guests: has("calm") ? [{ email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-24T19:42:00Z" }] : [],
  });
}

describe("headline", () => {
  it("gives each state from a snapshot of its own", () => {
    const request = { reason: "host network", origin: "session" as const, at: "2026-10-24T21:00:00Z" };
    expect(readHeadline(calm({ sample: sample({ at: NOW - 11 * MINUTE }) }))).toEqual({
      state: "signal-lost",
      cause: "silent",
      last: NOW - 11 * MINUTE,
      error: null,
    });
    expect(readHeadline(calm({ sample: sample({ server: server({ diskUsed: 230.4 * GB }) }) }))).toEqual({
      state: "storm",
      fact: { metric: "disk", share: (230.4 * GB) / (240 * GB), used: 230.4 * GB, total: 240 * GB, top: null },
    });
    expect(
      readHeadline(
        calm({
          protos: [
            proto("atlas", {
              status: "partial",
              services: [
                { name: "api", state: "running", health: "unhealthy" },
                { name: "tiles", state: "exited", health: null },
                { name: "db", state: "running", health: "healthy" },
              ],
            }),
            proto("shop"),
          ],
        }),
      ),
    ).toEqual({ state: "turbulence", fact: { proto: "atlas", services: ["api", "tiles"], kills: 0, others: 0 } });
    expect(
      readHeadline(
        calm({
          sample: sample({
            server: server({ memoryUsed: 14.56 * GB }),
            protos: [
              { name: "shop", cpu: 0.05, memory: 1.5 * GB },
              { name: "atlas", cpu: 0.02, memory: 6.2 * GB },
            ],
          }),
        }),
      ),
    ).toEqual({
      state: "heavy",
      cause: "metric",
      fact: { metric: "memory", share: (14.56 * GB) / (16 * GB), used: 14.56 * GB, total: 16 * GB, top: { proto: "atlas", share: (6.2 * GB) / (16 * GB), used: 6.2 * GB } },
    });
    expect(readHeadline(calm({ protos: [proto("notes", { memory: memory({ used: 1.84 * GIB }) })] }))).toEqual({
      state: "heavy",
      cause: "proto",
      proto: "notes",
      used: 1.84 * GIB,
      limit: 2 * GIB,
    });
    expect(
      readHeadline(
        calm({
          protos: [proto("atlas", { privileged_request: request }), proto("shop", { privileged_request: request })],
          guests: [{ email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-24T19:42:00Z" }],
        }),
      ),
    ).toEqual({
      state: "calm",
      count: 3,
      kinds: [
        { kind: "privilege-request", count: 2 },
        { kind: "guest-lost", count: 1 },
      ],
    });
    const skipped = (minutesAgo: number) => pulse("skipped", minutesAgo);
    expect(
      readHeadline(
        calm({
          pulsars: pulsars(
            [
              pulsar([skipped(10), skipped(70), pulse("success", 130), skipped(190)]),
              pulsar([skipped(40), pulse("failure", 100)], { name: "nightly" }),
            ],
            true,
          ),
        }),
      ),
    ).toEqual({ state: "on-hold", skipped: 3, since: NOW - 70 * MINUTE });
    expect(readHeadline(calm({ pulsars: pulsars([], true) }))).toEqual({ state: "on-hold", skipped: 0, since: null });
    expect(readHeadline(calm({ protos: [] }))).toEqual({ state: "dawn" });
    expect(
      readHeadline(
        calm({
          protos: [
            proto("shop", { status: "stopped", services: [{ name: "web", state: "exited", health: null }] }),
            proto("blog", { status: "stopped" }),
          ],
        }),
      ),
    ).toEqual({ state: "night", protos: 2 });
    expect(readHeadline(calm({ protos: [proto("shop"), proto("blog", { status: "stopped" })] }))).toEqual({
      state: "clear",
      running: 1,
      total: 2,
    });
  });

  it("gives the most serious state when situations add up", () => {
    // Remove the causes one by one, from the most serious: each time the next state takes the headline.
    const order: SkyState[] = [];
    for (const [index] of SKY_STATES.entries()) order.push(state(everything(SKY_STATES.slice(0, index) as unknown as SkyState[]))!);
    expect(order).toEqual([...SKY_STATES]);
  });

  it("tells a lost signal after more than 3 minutes without a sample, not at 3", () => {
    expect(state(calm({ sample: sample({ at: NOW - 3 * MINUTE }) }))).toBe("clear");
    expect(state(calm({ sample: sample({ at: NOW - 3 * MINUTE - 1 }) }))).toBe("signal-lost");
  });

  it("tells a lost signal when Docker fails, however fresh the sample", () => {
    expect(readHeadline(calm({ sample: sample({ at: NOW, error: "Cannot connect to the Docker daemon" }) }))).toEqual({
      state: "signal-lost",
      cause: "docker",
      last: NOW,
      error: "Cannot connect to the Docker daemon",
    });
  });

  it("is not a lost signal without any sample within 3 minutes of listening: a fresh server is still collecting", () => {
    expect(state(calm({ sample: null, listening: NOW }))).toBe("clear");
    expect(state(calm({ sample: null, listening: NOW - 3 * MINUTE }))).toBe("clear");
    expect(state(calm({ sample: null, listening: null }))).toBe("clear");
  });

  it("tells a lost signal without any sample more than 3 minutes after listening started", () => {
    expect(readHeadline(calm({ sample: null, listening: NOW - 3 * MINUTE - 1 }))).toEqual({
      state: "signal-lost",
      cause: "none",
      last: NOW - 3 * MINUTE - 1,
      error: null,
    });
    // A sample, however old the listening, tells the signal by its own age.
    expect(state(calm({ sample: sample(), listening: NOW - 60 * MINUTE }))).toBe("clear");
  });

  it("tells heavy weather from 85 % of a metric on, a storm from 95 %, not just below", () => {
    const at = (fields: Partial<ServerMetrics>) => state(calm({ sample: sample({ server: server(fields) }) }));
    expect(at({ cpu: 0.8499 })).toBe("clear");
    expect(at({ cpu: 0.85 })).toBe("heavy");
    expect(at({ cpu: 0.9499 })).toBe("heavy");
    expect(at({ cpu: 0.95 })).toBe("storm");
    expect(at({ memoryUsed: 0.8499 * 16 * GB })).toBe("clear");
    expect(at({ memoryUsed: 0.85 * 16 * GB })).toBe("heavy");
    expect(at({ memoryUsed: 0.95 * 16 * GB })).toBe("storm");
    expect(at({ diskUsed: 0.8499 * 240 * GB })).toBe("clear");
    expect(at({ diskUsed: 0.85 * 240 * GB })).toBe("heavy");
    expect(at({ diskUsed: 0.9499 * 240 * GB })).toBe("heavy");
    expect(at({ diskUsed: 0.95 * 240 * GB })).toBe("storm");
    // The network has no ceiling: it never makes the weather.
    expect(at({ networkReceived: 1e12 })).toBe("clear");
  });

  it("tells heavy weather from 90 % of the ceiling of a Proto on, not just below", () => {
    const at = (used: number) => state(calm({ protos: [proto("notes", { memory: memory({ used, limit: 2 * GIB }) })] }));
    expect(at(0.9 * 2 * GIB - 1)).toBe("clear");
    expect(at(0.9 * 2 * GIB)).toBe("heavy");
  });

  it("tells turbulence for a container its ceiling killed, and counts the other broken Protos", () => {
    expect(
      readHeadline(
        calm({
          protos: [
            proto("atlas", { memory: memory({ oom_kills: 3 }) }),
            proto("shop", { status: "partial", services: [{ name: "worker", state: "restarting", health: null }] }),
          ],
        }),
      ),
    ).toEqual({ state: "turbulence", fact: { proto: "shop", services: ["worker"], kills: 0, others: 1 } });
  });

  it("does not tell turbulence for a Proto stopped on purpose, nor a service never started", () => {
    expect(
      state(
        calm({
          protos: [
            proto("shop"),
            proto("blog", { status: "stopped", services: [{ name: "web", state: "exited", health: null }] }),
            proto("notes", { status: "partial", services: [{ name: "web", state: "running", health: null }, { name: "seed", state: "created", health: null }] }),
          ],
        }),
      ),
    ).toBe("clear");
  });

  it("tells turbulence for any service of a running Proto that exited: the exit code is not known", () => {
    // nebula proto list --json gives the state of a container, not its exit code: a job that ended with 0 counts.
    const job = proto("shop", { status: "partial", services: [{ name: "web", state: "running", health: null }, { name: "migrate", state: "exited", health: null }] });
    expect(readHeadline(calm({ protos: [job] }))).toEqual({ state: "turbulence", fact: { proto: "shop", services: ["migrate"], kills: 0, others: 0 } });
    const sick = proto("shop", { status: "running", services: [{ name: "web", state: "running", health: "unhealthy" }] });
    expect(state(calm({ protos: [sick] }))).toBe("turbulence");
  });

  it("counts the Pulses skipped while on hold, of each Pulsar until one that ran, since the oldest of them", () => {
    const skipped = (minutesAgo: number, started?: string) => pulse("skipped", minutesAgo, started ? { started } : {});
    expect(
      pausedPulses(
        pulsars(
          [
            pulsar([skipped(5), skipped(65), skipped(125, "not a date"), pulse("success", 185), skipped(245)]),
            pulsar([skipped(30)], { name: "nightly" }),
            pulsar([], { name: "never" }),
          ],
          true,
        ),
      ),
    ).toEqual({ skipped: 4, since: NOW - 65 * MINUTE });
    // Nothing skipped yet: no time to tell.
    expect(pausedPulses(pulsars([pulsar([pulse("failure", 10)])], true))).toEqual({ skipped: 0, since: null });
  });

  it("waits for the Protos before telling a state that needs them", () => {
    expect(readHeadline(calm({ protos: null }))).toBeNull();
    // What the sample alone tells does not wait.
    expect(state(calm({ protos: null, sample: sample({ error: "docker: not found" }) }))).toBe("signal-lost");
    expect(state(calm({ protos: null, sample: sample({ server: server({ cpu: 0.99 }) }) }))).toBe("storm");
  });

  it("tells dawn without a Proto, night with Protos none of which runs", () => {
    expect(state(calm({ protos: [] }))).toBe("dawn");
    expect(state(calm({ protos: [proto("shop", { status: "stopped" })] }))).toBe("night");
    expect(state(calm({ protos: [proto("shop", { status: "stopped" }), proto("blog", { status: "partial" })] }))).toBe("clear");
  });

  it("tells the next Pulse of every Proto, none while paused", () => {
    const soon = pulsar([], { name: "health", next: "2026-10-24T22:00:00Z" });
    const later = pulsar([], { proto: "shop", name: "nightly", next: "2026-10-25T03:00:00Z" });
    const never = pulsar([], { name: "once", next: null });
    expect(nextPulse(pulsars([later, never, soon]))).toEqual({ proto: "atlas", pulsar: "health", at: Date.parse("2026-10-24T22:00:00Z") });
    expect(nextPulse(pulsars([later, soon], true))).toBeNull();
    expect(nextPulse(pulsars([never]))).toBeNull();
    expect(nextPulse(null)).toBeNull();
  });

  it("is read by readSky beside the Inbox", () => {
    expect(readSky(calm({ protos: [] }))).toEqual({ inbox: [], headline: { state: "dawn" } });
  });
});
