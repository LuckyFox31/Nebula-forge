import type { AvailableVersion, BaseParts, RecoveryKitStatus } from "../shared/account.ts";
import type { ProtoGithubAccess } from "../shared/protos.ts";
import type { GuestsState } from "../shared/guests.ts";
import type { PulseReport, PulseStatus } from "../shared/pulsars.ts";
import { seedConfigs } from "./claude-config.ts";
import { seedEnv } from "./env.ts";
import { seedCharts } from "./charts.ts";
import { seedBlueprints } from "./blueprint.ts";
import { seedConnections } from "./github.ts";
import { seedMcp } from "./mcp.ts";
import { seedPlugins } from "./plugins.ts";
import { seedRepositories } from "./repositories.ts";
import { seedSkills } from "./skills.ts";
import { instantsOf, wallClock } from "../shared/planning.ts";
import { DEMO_DOMAIN, DEMO_TIMEZONE, type DemoProto, type DemoPulsar, type DemoState } from "./state.ts";

// The sample data of the demo mode: every state the interface shows (Proto stopped, partial or that
// Docker Compose cannot read, several Previews, Pulses failed or skipped, Pulsars paused, orphan
// volume, Guests expired or for good...), typed by the shared types, so that it cannot drift from what the real CLI gives.

const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const GIB = 2 ** 30;

/** The memory of the server of the demo, and the ceiling of every Proto without its own: half of it (ADR 0032). */
export const DEMO_MEMORY = 16 * GIB;
export const DEMO_PROTO_MEMORY = 8 * GIB;

/** The memory of a Proto of the demo: its own ceiling when given, what it uses, the processes killed for going beyond it in the last 24 hours. */
function memory(used: number | null, own: number | null = null, killed = 0) {
  return { limit: own ?? DEMO_PROTO_MEMORY, custom: own !== null, default: DEMO_PROTO_MEMORY, used: used === null ? null : Math.round(used), oom_kills: killed };
}
const GITHUB = "https://github.com/nebula-protos";

/** The access of a Proto to its repository of the organization of the Protos, as last read on GitHub. */
function githubAccess(repository: string, fields: Partial<ProtoGithubAccess> = {}): ProtoGithubAccess {
  return {
    connection: "organization",
    account: "nebula-protos",
    repository: `nebula-protos/${repository}`,
    state: "active",
    cause: null,
    reason: null,
    since: null,
    read_at: "2026-11-23T09:00:00Z",
    error: null,
    origin_outdated: false,
    ...fields,
  };
}

function preview(service: string, subdomain: string, port: number) {
  return { service, url: `https://${subdomain}.${DEMO_DOMAIN}`, port };
}

function protos(now: number): DemoProto[] {
  // The active sessions started with the server, hours ago.
  const started = new Date(now - 7 * HOUR).toISOString();
  return [
    {
      name: "first-light",
      path: "/home/dev/protos/first-light",
      status: "running",
      services: [{ name: "web", state: "running", health: null }],
      error: null,
      previews: [preview("web", "first-light", 5173)],
      session: "active",
      session_started: started,
      github: `${GITHUB}/first-light`,
      memory: memory(0.4 * GIB),
      ports: { web: [5173] },
    },
    {
      name: "shop",
      path: "/home/dev/protos/shop",
      status: "running",
      services: [
        { name: "web", state: "running", health: null },
        { name: "api", state: "running", health: "healthy" },
        { name: "db", state: "running", health: "healthy" },
        { name: "worker", state: "running", health: null },
      ],
      error: null,
      previews: [preview("web", "shop", 3000), preview("api", "shop-api", 8080)],
      session: "active",
      session_started: started,
      // Opened from the Observatory a moment ago: it stops itself once idle.
      code_server: "running",
      github: `${GITHUB}/shop`,
      github_access: githubAccess("shop"),
      // Given more than the default: its worker builds large exports.
      memory: memory(3.2 * GIB, 12 * GIB),
      ports: { web: [3000], api: [8080, 9229], db: [5432], worker: [] },
    },
    {
      name: "atlas",
      path: "/home/dev/protos/atlas",
      status: "partial",
      services: [
        { name: "api", state: "running", health: "unhealthy" },
        { name: "tiles", state: "exited", health: null },
        { name: "db", state: "running", health: "healthy" },
      ],
      error: null,
      previews: [preview("api", "atlas", 4000)],
      session: "failed",
      github: `${GITHUB}/atlas`,
      // Taken out of the installation on GitHub: it keeps running, without access to its repository.
      github_access: githubAccess("atlas", { state: "lost", cause: "repository", reason: "the GitHub App of nebula-protos no longer reaches its repository: deleted, transferred, or taken out of its installation", since: new Date(now - 3 * HOUR).toISOString() }),
      // Held to 2 GiB, which its tiles went beyond: the kernel killed them, in atlas alone (the Inbox).
      memory: memory(1.2 * GIB, 2 * GIB, 3),
      // Asked by its Claude session, after the warden refused its tiles: waiting for the owner.
      privileged_request: {
        reason: "tiles renders the maps with Docker in Docker, which needs a privileged container",
        origin: "session",
        at: new Date(now - 42 * MINUTE).toISOString().replace(/\.\d+Z$/, "Z"),
      },
      ports: { api: [4000], tiles: [8081], db: [5432] },
    },
    {
      name: "blog",
      path: "/home/dev/protos/blog",
      status: "stopped",
      services: [
        { name: "web", state: "exited", health: null },
        { name: "db", state: "exited", health: null },
      ],
      error: null,
      previews: [preview("web", "blog", 4321)],
      session: "inactive",
      github: `${GITHUB}/weblog`,
      // Renamed on GitHub: its origin is to correct.
      github_access: githubAccess("weblog", { origin_outdated: true }),
      memory: memory(null),
      ports: { web: [4321], db: [5432] },
    },
    {
      name: "notes",
      path: "/home/dev/protos/notes",
      status: "running",
      services: [{ name: "app", state: "running", health: null }],
      error: null,
      previews: [],
      session: "inactive",
      github: null,
      // Its account was disconnected before its repository was read (githubLoss).
      github_access: githubAccess("notes", { connection: "6f5e4d3c2b1a", account: "former-client", repository: null }),
      privileged: true,
      // Held to 2 GiB, and near it: the Inbox offers to raise its ceiling.
      memory: memory(1.84 * GIB, 2 * GIB),
      ports: { app: [8000] },
    },
    {
      name: "sketch",
      path: "/home/dev/protos/sketch",
      status: "stopped",
      services: [],
      error: "services.web.ports must be a list: compose.yml, line 7",
      previews: [],
      session: "active",
      session_started: started,
      github: "https://github.com/octocat/sketch",
      // Its account is suspended on GitHub (githubLoss).
      github_access: githubAccess("sketch", { connection: "5d4c3b2a1908", account: "octocat", repository: "octocat/sketch" }),
      memory: memory(0.3 * GIB),
      ports: {},
    },
  ];
}

function pulsars(): DemoPulsar[] {
  return [
    { proto: "shop", name: "nightly-tests", kind: "shell", command: "npm test", schedule: "*-*-* 03:00:00", modify: false, timeout: 30, enabled: true },
    {
      proto: "shop",
      name: "deps-update",
      kind: "claude",
      prompt: "Update the dependencies that have a new minor or patch version, run the tests, and open a draft pull request if they pass.",
      schedule: "Mon,Thu *-*-* 08:30:00",
      modify: true,
      timeout: 45,
      max_turns: 50,
      model: "sonnet",
      enabled: true,
    },
    {
      proto: "shop",
      name: "weekly-report",
      kind: "claude",
      prompt: "Summarise the commits of the week in REPORT.md.",
      schedule: "Fri *-*-* 17:00:00",
      modify: false,
      timeout: 30,
      max_turns: 20,
      model: "haiku",
      enabled: false,
    },
    { proto: "atlas", name: "health-check", kind: "shell", command: "./scripts/check-tiles.sh", schedule: "*-*-* *:15:00", modify: false, timeout: 5, enabled: true },
    { proto: "blog", name: "backup-check", kind: "shell", command: "./scripts/check-backup.sh", schedule: "*-*-01 04:00:00", modify: false, timeout: 15, enabled: true },
    { proto: "first-light", name: "office-hours", kind: "shell", command: "date", schedule: "Mon..Fri *-*-* 09..18:00:00", modify: false, timeout: 1, enabled: true },
  ];
}

/** A generator of numbers from 0 to 1, always the same from the same seed: the demo looks the same at each start. */
function random(seed: number) {
  let value = seed;
  return () => {
    value = (value * 1103515245 + 12345) % 2147483648;
    return value / 2147483648;
  };
}

const OUTPUTS: Record<string, Record<PulseStatus, string>> = {
  shell: {
    success: "> shop@1.4.0 test\n> vitest run\n\n ✓ test/cart.test.ts (14 tests)\n ✓ test/checkout.test.ts (9 tests)\n\n Test Files  2 passed (2)\n      Tests  23 passed (23)\n",
    failure: " ✓ test/cart.test.ts (14 tests)\n ✗ test/checkout.test.ts > applies the discount once\n   AssertionError: expected 90 to be 81\n\n Test Files  1 failed | 1 passed (2)\n",
    timeout: "Generating the tiles of zoom level 14...\nGenerating the tiles of zoom level 15...\n",
    quota: "",
    skipped: "",
  },
  claude: {
    success: "Updated 4 dependencies (vite 8.3.1 → 8.3.2, vue 3.5.42 → 3.5.43, pinia, zod). All 23 tests pass. Opened the draft pull request.",
    failure: "The update of zod to 4.2 breaks the schema of the checkout: I left it out, but the tests still fail on main.",
    timeout: "Still running the tests when the time ran out.",
    quota: "Claude usage limit reached: the Pulse will run again at its next schedule.",
    skipped: "",
  },
};

/** The Pulses of the last two weeks, at the times of their Pulsar, each with its report; those of shop over 90 days. */
function pulses(now: number, list: DemoPulsar[]): PulseReport[] {
  const next = random(42);
  const reports: PulseReport[] = [];
  // How often each one ran, and its luck: atlas fails often, so that a series of failures shows.
  const plans: Record<string, { every: number; count: number; failures: number }> = {
    "shop.nightly-tests": { every: DAY, count: 14, failures: 0.15 },
    "shop.deps-update": { every: 3.5 * DAY, count: 4, failures: 0.25 },
    "shop.weekly-report": { every: 7 * DAY, count: 2, failures: 0 },
    "atlas.health-check": { every: HOUR, count: 24, failures: 0.45 },
    "blog.backup-check": { every: 30 * DAY, count: 1, failures: 0 },
    "first-light.office-hours": { every: HOUR, count: 6, failures: 0 },
  };
  for (const pulsar of list) {
    const plan = plans[`${pulsar.proto}.${pulsar.name}`]!;
    for (let index = 0; index < plan.count; index++) {
      const started = now - (index + 1) * plan.every + next() * 10 * 60 * 1000;
      const roll = next();
      let status: PulseStatus = roll < plan.failures ? "failure" : "success";
      if (pulsar.name === "deps-update" && index === 2) status = "quota";
      // Three failures in a row, a skipped Pulse between them: a series of failures, as the frieze of the
      // Pulses and the Inbox show it.
      if (pulsar.name === "health-check" && index < 4) status = index === 1 ? "skipped" : "failure";
      if (pulsar.name === "health-check" && index === 4) status = "success";
      if (pulsar.name === "health-check" && index === 5) status = "timeout";
      if (pulsar.name === "nightly-tests" && index === 6) status = "skipped";
      reports.push(pulseReport(pulsar, started, status, next));
    }
  }
  // The older Pulses of shop, up to the 90 days the CLI keeps (the frieze of its tab Pulsars), from a
  // generator of their own, so that the recent ones above, and what the Inbox reads of them, stay the same.
  const older = random(90);
  const histories: Record<string, { every: number; until: number; failures: number }> = {
    "shop.nightly-tests": { every: DAY, until: 89 * DAY, failures: 0.08 },
    "shop.deps-update": { every: 3.5 * DAY, until: 89 * DAY, failures: 0.1 },
    "shop.weekly-report": { every: 7 * DAY, until: 89 * DAY, failures: 0 },
  };
  for (const pulsar of list) {
    const history = histories[`${pulsar.proto}.${pulsar.name}`];
    if (!history) continue;
    const plan = plans[`${pulsar.proto}.${pulsar.name}`]!;
    for (let index = plan.count; (index + 1) * history.every <= history.until; index++) {
      const started = now - (index + 1) * history.every + older() * 10 * 60 * 1000;
      const roll = older();
      let status: PulseStatus = roll < history.failures ? "failure" : "success";
      // A day of the quota of Claude, and a few days of the global pause, as the frieze shows them.
      if (pulsar.name === "deps-update" && index === 9) status = "quota";
      if (pulsar.name === "nightly-tests" && index >= 40 && index < 43) status = "skipped";
      if (pulsar.name === "nightly-tests" && index === 25) status = "failure";
      reports.push(pulseReport(pulsar, started, status, older));
    }
  }
  return reports;
}

/** A Pulse of a Pulsar, started at a time, with what it printed. */
export function pulseReport(pulsar: DemoPulsar, started: number, status: PulseStatus, next: () => number = Math.random): PulseReport {
  const stamp = new Date(started).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const ran = status !== "skipped" && status !== "quota";
  const pullRequest = pulsar.modify && status === "success" ? `${GITHUB}/${pulsar.proto}/pull/${12 + Math.floor(next() * 30)}` : null;
  return {
    id: `${pulsar.proto}.${pulsar.name}.${stamp}`,
    proto: pulsar.proto,
    pulsar: pulsar.name,
    kind: pulsar.kind,
    status,
    reason: status === "skipped" ? "all the Pulsars were paused" : null,
    started: new Date(started).toISOString(),
    duration: status === "skipped" ? 0 : status === "timeout" ? pulsar.timeout * 60 : Math.round(8 + next() * (pulsar.kind === "claude" ? 600 : 90)),
    exit_code: status === "success" ? 0 : status === "failure" ? 1 : null,
    turns: pulsar.kind === "claude" && ran ? Math.round(4 + next() * 30) : null,
    pull_request: pullRequest,
    clone: status === "failure" || status === "timeout" ? `/home/dev/.local/state/nebula/pulses/${pulsar.proto}.${pulsar.name}` : null,
    output: OUTPUTS[pulsar.kind]![status],
  };
}

/** The state the demo starts from, around a time. */
export function seed(now: number): DemoState {
  const list = pulsars();
  const seeded = protos(now);
  return {
    protos: seeded,
    nursery: { session: "active", session_started: new Date(now - 7 * HOUR).toISOString() },
    volumes: [
      { name: "shop_db", proto: "shop", size: 1_480_000_000, status: "used", containers: [{ name: "shop-db-1", state: "running" }] },
      { name: "shop_uploads", proto: "shop", size: 326_000_000, status: "used", containers: [{ name: "shop-web-1", state: "running" }] },
      { name: "atlas_pgdata", proto: "atlas", size: 4_920_000_000, status: "used", containers: [{ name: "atlas-db-1", state: "running" }] },
      { name: "atlas_tiles", proto: "atlas", size: 12_700_000_000, status: "used", containers: [{ name: "atlas-tiles-1", state: "exited" }] },
      { name: "blog_db", proto: "blog", size: 88_000_000, status: "used", containers: [{ name: "blog-db-1", state: "exited" }] },
      { name: "old-api_data", proto: "old-api", size: 2_150_000_000, status: "orphan", containers: [] },
      { name: "4f9c1e0b7a2d", proto: null, size: null, status: "orphan", containers: [] },
    ],
    clean: {
      images: { count: 7, bytes: 3_412_000_000 },
      containers: { count: 3, bytes: 48_200_000 },
      build_cache: { count: 52, bytes: 1_870_000_000 },
      total: 3_412_000_000 + 48_200_000 + 1_870_000_000,
    },
    pulsars: list,
    paused: false,
    pulses: pulses(now, list),
    skills: seedSkills(now),
    configs: seedConfigs(),
    ...seedMcp(),
    plugins: seedPlugins(),
    env: seedEnv(now),
    connections: seedConnections(),
    repositories: seedRepositories(seeded.filter((proto) => proto.github?.startsWith(`${GITHUB}/`)).map((proto) => proto.name)),
    installs: {},
    blueprints: seedBlueprints(),
    charts: seedCharts(),
  };
}

/** The email of the owner of the Nebula of the demo: never a Guest. */
export const DEMO_OWNER = "you@example.com";
/** The version of Nebula the demo says is installed, as /etc/nebula/version would (ADR 0040). */
export const DEMO_VERSION = "1.0.0";
/** The version the demo says sudo nebula update would propose, as /etc/nebula/forge-status.json would. */
/**
 * Whether the backups and the alerts are set up, as the Forge notes it (ADR 0038): both were skipped at the
 * installation, so that the Inbox reminds them.
 */
export const DEMO_BASE: BaseParts = { backups: false, alerts: false };

export const DEMO_AVAILABLE: AvailableVersion = {
  version: "1.1.0",
  major: false,
  prerelease: false,
  url: "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v1.1.0",
  checkedAt: null,
};

/** The Recovery Kit of the demo, made before the last change of its configuration: the Inbox asks for a new one. */
export const DEMO_RECOVERY_KIT: RecoveryKitStatus = {
  configChangedAt: "2026-11-20T09:12:00Z",
  exportedAt: "2026-11-02T18:40:00Z",
  stale: true,
};

/**
 * The Guests the demo starts with, around a time, one per kind of row of the timeline of the page
 * Guests: an access that ends in 7 days, one for good, one ended 2 days ago, and one whose last day is
 * today in the time zone of the demo (in 5 hours, or a minute before midnight when that comes first).
 */
export function seedGuests(now: number): GuestsState {
  const at = (offset: number) => new Date(now + offset).toISOString();
  const wall = wallClock(now, DEMO_TIMEZONE);
  const beforeMidnight = now + (Math.floor(wall / DAY) + 1) * DAY - wall - MINUTE;
  const today = Math.max(now + MINUTE, Math.min(now + 5 * HOUR, beforeMidnight));
  // Seven days later on the wall clock, a change of the clocks in between or not.
  const inAWeek = instantsOf(wall + 7 * DAY, DEMO_TIMEZONE)[0] ?? now + 7 * DAY;
  return {
    guests: [
      { email: "alice@client.example", protos: ["shop"], expiresAt: new Date(inAWeek).toISOString() },
      { email: "bob@studio.example", protos: ["atlas", "shop"], expiresAt: null },
      { email: "carol@friends.example", protos: ["blog"], expiresAt: at(-2 * DAY) },
      { email: "dan@agency.example", protos: ["first-light"], expiresAt: new Date(today).toISOString() },
    ],
    protos: { shop: { requireMfa: true } },
  };
}
