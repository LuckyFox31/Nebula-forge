import { describe, expect, it } from "vitest";
import type { Guest } from "../shared/guests.ts";
import type { Proto, ProtoMemory } from "../shared/protos.ts";
import type { PulsarsOverview, PulseStatus, PulseSummary, RecentPulsar } from "../shared/pulsars.ts";
import { failureStreak, readInbox, readSky, type SkySnapshot } from "../src/lib/sky.ts";

// The Inbox of the sky (spec #195): each kind of item, their order, the thresholds, and an item that
// leaves with its cause. The snapshots are built by hand: the module reads nothing else.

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

function snapshot(fields: Partial<SkySnapshot> = {}): SkySnapshot {
  return { now: NOW, sample: null, protos: [], pulsars: pulsars([]), guests: [], ...fields };
}

const kinds = (shot: SkySnapshot) => readInbox(shot).map((item) => item.id);

describe("Inbox", () => {
  it("is empty when nothing waits, and while nothing is read yet", () => {
    expect(readInbox(snapshot({ protos: [proto("shop")] }))).toEqual([]);
    expect(readInbox(snapshot({ protos: null, pulsars: null, guests: null }))).toEqual([]);
    expect(readSky(snapshot())).toEqual({ inbox: [] });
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
    });
    expect(kinds(shot)).toEqual([
      "memory-killed:atlas",
      "privilege-request:shop",
      "privilege-request:atlas",
      "memory-near:notes",
      "memory-near:blog",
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
