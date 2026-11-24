import { describe, expect, it } from "vitest";
import type { Proto } from "../shared/protos.ts";
import type { PulseSummary, RecentPulsar } from "../shared/pulsars.ts";
import { demoWeather } from "../src/lib/demo-weather.ts";
import { readHeadline, SKY_STATES, type SkySnapshot } from "../src/lib/sky.ts";

// The switch of the weather of the demo mode (#201): from the snapshot of the demo, whatever its own
// weather, each state asked for is the one the headline reads.

const NOW = Date.parse("2026-10-24T21:42:00Z");
const GIB = 2 ** 30;

function proto(name: string, fields: Partial<Proto> = {}): Proto {
  return {
    name,
    path: `/home/dev/protos/${name}`,
    status: "running",
    services: [
      { name: "web", state: "running", health: "healthy" },
      { name: "db", state: "running", health: null },
    ],
    error: null,
    previews: [],
    session: "active",
    github: null,
    codeServerUrl: `https://code.example.com/${name}/`,
    code_server: "stopped",
    privileged: false,
    privileged_request: null,
    memory: { limit: 2 * GIB, custom: false, default: 2 * GIB, used: 0.5 * GIB, oom_kills: 0 },
    restartNeeded: false,
    ...fields,
  };
}

function failure(minutesAgo: number): PulseSummary {
  return {
    id: `atlas.health.${minutesAgo}`,
    proto: "atlas",
    pulsar: "health",
    kind: "shell",
    status: "failure",
    reason: null,
    started: new Date(NOW - minutesAgo * 60_000).toISOString(),
    duration: 3,
    exit_code: 1,
    turns: null,
    pull_request: null,
    clone: null,
  };
}

const health: RecentPulsar = {
  proto: "atlas",
  name: "health",
  kind: "shell",
  command: "./check.sh",
  schedule: "hourly",
  modify: false,
  timeout: 5,
  enabled: true,
  next: new Date(NOW + 15 * 60_000).toISOString(),
  lastPulse: failure(10),
  recent: [failure(10), failure(70), failure(130)],
};

/** The demo as it starts: a Proto killed by its ceiling and near it, a request, a failing Pulsar, a lost Guest. */
const demo: SkySnapshot = {
  disconnected: [], connections: [],
  now: NOW,
  listening: NOW - 30 * 60_000,
  sample: {
    at: NOW - 5_000,
    server: { cpu: 0.2, memoryUsed: 6.4e9, memoryTotal: 16e9, diskUsed: 62e9, diskTotal: 160e9, networkReceived: 2e5, networkSent: 1e5 },
    protos: [{ name: "atlas", cpu: 0.1, memory: 2.4e9 }],
    error: null,
    uptime: 12 * 86_400,
  },
  protos: [
    proto("atlas", {
      status: "partial",
      services: [
        { name: "api", state: "running", health: "unhealthy" },
        { name: "tiles", state: "exited", health: null },
      ],
      memory: { limit: 2 * GIB, custom: true, default: 4 * GIB, used: 1.9 * GIB, oom_kills: 3 },
      privileged_request: { reason: "Docker in Docker", origin: "session", at: "2026-10-24T21:00:00Z" },
    }),
    proto("shop"),
    proto("blog", { status: "stopped", services: [{ name: "web", state: "exited", health: null }] }),
  ],
  pulsars: { paused: false, pulsars: [health] },
  guests: [{ email: "carol@friends.example", protos: ["blog"], expiresAt: "2026-10-22T21:42:00Z" }],
};

describe("weather of the demo", () => {
  it("starts in turbulence, as the demo data says", () => {
    expect(readHeadline(demo)?.state).toBe("turbulence");
  });

  for (const state of SKY_STATES) {
    it(`gives the headline ${state}`, () => {
      expect(readHeadline(demoWeather(demo, state))?.state).toBe(state);
    });
  }

  it("gives each state from a calm demo too: nothing broken, nothing waiting", () => {
    const calm = demoWeather(demo, "clear");
    for (const state of SKY_STATES) expect(readHeadline(demoWeather(calm, state))?.state).toBe(state);
  });
});
