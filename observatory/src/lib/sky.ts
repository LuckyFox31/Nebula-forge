import type { AvailableVersion, BaseParts, RecoveryKitStatus } from "../../shared/account.ts";
import { hasLostAccess, type Guest } from "../../shared/guests.ts";
import type { DisconnectedAccount, GithubConnection } from "../../shared/github.ts";
import type { Sample } from "../../shared/metrics.ts";
import { type GithubLoss, NEAR_MEMORY_LIMIT, type PrivilegeRequest, type Proto } from "../../shared/protos.ts";
import type { PulsarsOverview, PulseSummary } from "../../shared/pulsars.ts";

// The sky of Nebula (spec #195, "Module « ciel »"): from a snapshot of what the Observatory knows, what
// the owner must see. Pure, without Vue nor state: the same snapshot always gives the same sky, and the
// overview, the page Inbox, the count of the sidebar and the badge of the tab of the phone all read it,
// through the store stores/sky.ts.
//
// It gives the Inbox (CONTEXT.md): what waits on a decision or an action of the owner, from the most to
// the least serious. An item is never kept nor postponed: it is read again from the facts at each
// change, and leaves as soon as its cause does. It absorbs the alerts of the overview before Equinox
// (the ceiling of memory of a Proto, a Guest who lost their access).
//
// It gives the headline of the overview (#201): in one word the weather of Nebula, then the single fact
// that matters most. Nine states, from the most serious to the least (SKY_STATES): the most serious one
// that happens takes the headline, the others stay visible in the Inbox or the sky. The thresholds are
// fixed, never set (spec #195): no sample for more than 3 minutes, 85 % and 95 % of a metric of the
// server, 90 % of the ceiling of a Proto (NEAR_MEMORY_LIMIT).
//
// The bars of the sky (#202) are read from the same snapshot, beside the Inbox and the headline.

/** What the Observatory knows of Nebula at one time; null for what is not read yet. */
export interface SkySnapshot {
  /** Milliseconds since the epoch: the ages and the ends of the accesses are counted from it. */
  now: number;
  /** The last sample of the server, its time and the error of Docker if any; null before the first. */
  sample: Sample | null;
  /**
   * Milliseconds since the epoch the samples were listened to since; null while they are not. Without
   * any sample for longer than SIGNAL_LOST_MS since then, the signal is lost all the same.
   */
  listening: number | null;
  /** The Protos, live, with their state, their services, their memory and their ceiling. */
  protos: Proto[] | null;
  /** The Pulsars of every Proto with their recent Pulses, and the global pause (GET /api/pulsars). */
  pulsars: PulsarsOverview | null;
  /** The Guests, as their state file holds them. */
  guests: Guest[] | null;
  /** The GitHub connections (ADR 0035), as last read on GitHub. */
  connections: GithubConnection[] | null;
  /** The accounts the owner disconnected, on which Protos depend. */
  disconnected: DisconnectedAccount[];
  /** The version sudo nebula update would propose (ADR 0040); null or absent when there is none, or not read yet. */
  available?: AvailableVersion | null;
  /** The last Recovery Kit against the configuration (#253); null or absent when the Forge did not say, or not read. */
  recoveryKit?: RecoveryKitStatus | null;
  /** Whether the backups and the alerts are set up (ADR 0038); null or absent when the Forge does not say, or not read yet. */
  base?: BaseParts | null;
}

/**
 * The kinds of items of the Inbox, from the most serious to the least: a Proto that lost a container to
 * its ceiling (it broke), a request for a Privileged Proto (a session waits on the owner), a Proto near
 * its ceiling (it is about to break), the organization of the Protos not connected yet (no Proto can have a
 * repository on GitHub), a GitHub connection out of reach, a Proto out of reach of its own repository, a
 * Pulsar that keeps failing, a Guest whose access ended, backups then alerts not set up (nothing is broken,
 * but nothing would save the data, nor tell the owner that something broke), a Recovery Kit to make again (the
 * configuration changed since the last one: a rebuild would lose the change), a new version of Nebula (nothing
 * is broken: the owner decides when to install it, over SSH).
 */
export const INBOX_KINDS = [
  "memory-killed",
  "privilege-request",
  "memory-near",
  "github-organization",
  "github-connection",
  "github-repository",
  "pulsar-failing",
  "guest-lost",
  "backups-missing",
  "alerts-missing",
  "recovery-kit",
  "version-available",
] as const;
export type InboxKind = (typeof INBOX_KINDS)[number];

/**
 * The reminders of the Inbox: parts of the base the owner may have skipped on purpose at the installation (ADR 0038).
 * They wait in the Inbox, and in its count, until they are set up, but never change the weather of the headline: an
 * installation without them would stay calm for good, and the headline would no longer tell anything of the Protos.
 */
export const REMINDER_KINDS: readonly InboxKind[] = ["backups-missing", "alerts-missing"];

/** A Pulsar is in the Inbox from this many failures in a row on. */
export const FAILURE_STREAK = 3;

/** What every item has: a key that stays the same while its cause lasts, and since when it waits. */
interface InboxBase {
  /** Stable while the cause lasts: the key of a list. */
  id: string;
  /** Milliseconds since the epoch the item waits since, for its age; null when it is about now, without a start. */
  since: number | null;
}

/** A Proto asks to become a Privileged Proto (ADR 0030): Review, on the page of the Proto. */
export interface PrivilegeRequestItem extends InboxBase {
  kind: "privilege-request";
  proto: string;
  request: PrivilegeRequest;
}

/** A Proto uses NEAR_MEMORY_LIMIT of its ceiling or more (ADR 0032): raise its ceiling. */
export interface MemoryNearItem extends InboxBase {
  kind: "memory-near";
  proto: string;
  /** In bytes. */
  used: number;
  limit: number;
}

/** The kernel killed processes of a Proto for going beyond its ceiling in the last 24 hours. */
export interface MemoryKilledItem extends InboxBase {
  kind: "memory-killed";
  proto: string;
  kills: number;
  /** In bytes; null while nothing of it runs, or without a ceiling known. */
  used: number | null;
  limit: number | null;
}

/** Why Nebula reaches nothing of a whole connection, or may read nothing of it. */
export type ConnectionLoss = Extract<GithubLoss, "needs-key" | "missing" | "suspended" | "permissions" | "disconnected" | "unknown-connection">;

/** A GitHub connection to connect again, or one out of reach or disconnected on which Protos depend: a single item, whatever their number. */
export interface GithubConnectionItem extends InboxBase {
  kind: "github-connection";
  connection: string;
  /** The name of its account; its id when Nebula no longer knows it. */
  account: string;
  managed: boolean;
  cause: ConnectionLoss;
  protos: string[];
  /** Why GitHub could not be read since: its state is the last known one; null otherwise. */
  error: string | null;
}

/** A Proto that lost its own repository, its connection being well. */
export interface GithubRepositoryItem extends InboxBase {
  kind: "github-repository";
  proto: string;
  account: string;
  cause: Extract<GithubLoss, "repository" | "transferred" | "forbidden">;
  /** Where its repository is granted again on GitHub, when that is what it takes; else null. */
  manageUrl: string | null;
}

/** A Pulsar failed FAILURE_STREAK times in a row or more: its last report tells why. */
export interface PulsarFailingItem extends InboxBase {
  kind: "pulsar-failing";
  proto: string;
  pulsar: string;
  /** The failures in a row, skipped Pulses aside. */
  failures: number;
  /** Its last failed Pulse: its status and exit code say why, its report is opened from it. */
  last: PulseSummary;
}

/** A Guest whose access ended, still listed on Protos (ADR 0020): extend it, or remove them. */
export interface GuestLostItem extends InboxBase {
  kind: "guest-lost";
  guest: Guest;
}

/**
 * A new version of Nebula (ADR 0040): the owner installs it over SSH, with sudo nebula update, which shows its notes
 * and asks first. The Observatory only says it, and links to its notes.
 */
export interface VersionAvailableItem extends InboxBase {
  kind: "version-available";
  available: AvailableVersion;
}

/**
 * The organization of the Protos is not connected yet (ADR 0038): no Proto can have a repository on GitHub until the
 * owner connects it, from Account, by the path of the GitHub connections.
 */
export interface GithubOrganizationItem extends InboxBase {
  kind: "github-organization";
}

/** The backups are not set up: the owner sets them up over SSH, with sudo nebula configure backups. */
export interface BackupsMissingItem extends InboxBase {
  kind: "backups-missing";
}

/** The alerts on the phone are not set up: the owner sets them up over SSH, with sudo nebula configure alerts. */
export interface AlertsMissingItem extends InboxBase {
  kind: "alerts-missing";
}

/**
 * The Recovery Kit to make again (#253): none was downloaded yet, or the configuration changed since the last one. The
 * owner makes it over SSH, with sudo nebula export: the Observatory never sees a kit nor its passphrase.
 */
export interface RecoveryKitItem extends InboxBase {
  kind: "recovery-kit";
  /** When the last kit downloaded was made; null when none was. */
  exportedAt: string | null;
}

export type InboxItem =
  | PrivilegeRequestItem
  | GithubOrganizationItem
  | BackupsMissingItem
  | AlertsMissingItem
  | MemoryNearItem
  | MemoryKilledItem
  | GithubConnectionItem
  | GithubRepositoryItem
  | PulsarFailingItem
  | GuestLostItem
  | RecoveryKitItem
  | VersionAvailableItem;

/**
 * The states of the headline, from the most serious to the least: no fresh sample or Docker failing
 * (signal-lost), a metric of the server at 95 % or more (storm), a Proto broken without being asked
 * (turbulence), a metric at 85 % or more or a Proto near its ceiling (heavy), something in the Inbox
 * (calm), every Pulsar paused (on-hold), no Proto (dawn), no Proto running (night), nothing (clear).
 * Interface words, translated (headline.<state>.* of the language files), not words of the domain.
 */
export const SKY_STATES = ["signal-lost", "storm", "turbulence", "heavy", "calm", "on-hold", "dawn", "night", "clear"] as const;
export type SkyState = (typeof SKY_STATES)[number];

/** Without a new sample for longer than this, the Observatory no longer knows the state of Nebula. */
export const SIGNAL_LOST_MS = 3 * 60_000;
/** From this share of the server on, a metric is a storm warning: Docker or a database may stop. */
export const STORM_AT = 0.95;
/** From this share on, it is heavy weather. */
export const HEAVY_AT = 0.85;

/** The metrics of the server that fill up: the network has no ceiling, so no share. */
export const SERVER_METRICS = ["disk", "memory", "cpu"] as const;
export type ServerMetric = (typeof SERVER_METRICS)[number];

/** A metric of the server at its fullest, and the Proto that uses the most of it in the same sample, if any. */
export interface MetricFact {
  metric: ServerMetric;
  /** From 0 to 1. */
  share: number;
  /** In bytes for the memory and the disk; null for the CPU. */
  used: number | null;
  total: number | null;
  /** The Proto that uses the most of the CPU or the memory; null for the disk, and when no Proto runs. */
  top: { proto: string; share: number; used: number | null } | null;
}

/** A Proto broken without being asked: services that stopped or are unhealthy, containers its ceiling killed. */
export interface TurbulenceFact {
  proto: string;
  /** Its services that exited, died, restart over and over, or are unhealthy, while the Proto runs. */
  services: string[];
  /** The processes the kernel killed for going beyond its ceiling in the last 24 hours. */
  kills: number;
  /** How many other Protos are broken too. */
  others: number;
}

/** The headline: its state and the facts its phrase tells. */
export type Headline =
  | {
      state: "signal-lost";
      /**
       * silent: no sample for more than SIGNAL_LOST_MS; none: no sample at all, more than SIGNAL_LOST_MS
       * after the samples were listened to; docker: Docker did not answer the last sample.
       */
      cause: "silent" | "none" | "docker";
      /** When the last sample was taken, in milliseconds; for the cause none, when the listening started. */
      last: number;
      /** What Docker said, for the cause docker. */
      error: string | null;
    }
  | { state: "storm"; fact: MetricFact }
  | { state: "turbulence"; fact: TurbulenceFact }
  | { state: "heavy"; cause: "metric"; fact: MetricFact }
  | { state: "heavy"; cause: "proto"; proto: string; used: number; limit: number }
  | {
      state: "calm";
      /** The items of the Inbox, and how many of each kind, in the order of INBOX_KINDS. */
      count: number;
      kinds: { kind: InboxKind; count: number }[];
    }
  | {
      state: "on-hold";
      /** The Pulses skipped since every Pulsar was paused, as their reports tell. */
      skipped: number;
      /** When the first of them was skipped, in milliseconds; null before any. */
      since: number | null;
    }
  | { state: "dawn" }
  | { state: "night"; protos: number }
  | { state: "clear"; running: number; total: number };

/** What the sky gives of a snapshot. */
export interface Sky {
  /** Sorted from the most serious to the least. */
  inbox: InboxItem[];
  /** The weather of Nebula; null while the Protos are not read yet and nothing worse is known. */
  headline: Headline | null;
}

/** The sky of a snapshot. */
export function readSky(snapshot: SkySnapshot): Sky {
  const inbox = readInbox(snapshot);
  return { inbox, headline: readHeadline(snapshot, inbox) };
}

/**
 * The headline of a snapshot: the most serious state that happens (SKY_STATES). The inbox is the one of
 * the same snapshot (readInbox), given to be read once. Without a sample, the states of the metrics are
 * passed over: a fresh server has none yet, which is not a lost signal for SIGNAL_LOST_MS after the
 * samples were listened to; beyond, it is (spec #195: no sample for more than 3 minutes).
 */
export function readHeadline(snapshot: SkySnapshot, inbox: InboxItem[] = readInbox(snapshot)): Headline | null {
  const { sample, protos, now } = snapshot;
  if (sample) {
    if (sample.error !== null) return { state: "signal-lost", cause: "docker", last: sample.at, error: sample.error };
    if (now - sample.at > SIGNAL_LOST_MS) return { state: "signal-lost", cause: "silent", last: sample.at, error: null };
  } else if (snapshot.listening !== null && now - snapshot.listening > SIGNAL_LOST_MS) {
    return { state: "signal-lost", cause: "none", last: snapshot.listening, error: null };
  }
  const fullest = sample ? fullestMetric(sample) : null;
  if (fullest && fullest.share >= STORM_AT) return { state: "storm", fact: fullest };
  // Below, every state needs the Protos.
  if (protos === null) return null;
  const turbulence = readTurbulence(protos);
  if (turbulence) return { state: "turbulence", fact: turbulence };
  if (fullest && fullest.share >= HEAVY_AT) return { state: "heavy", cause: "metric", fact: fullest };
  const near = fullestProto(protos);
  if (near) return { state: "heavy", cause: "proto", ...near };
  const waiting = inbox.filter((item) => !REMINDER_KINDS.includes(item.kind));
  if (waiting.length > 0) {
    const kinds = INBOX_KINDS.map((kind) => ({ kind, count: waiting.filter((item) => item.kind === kind).length })).filter(
      (kind) => kind.count > 0,
    );
    return { state: "calm", count: waiting.length, kinds };
  }
  if (snapshot.pulsars?.paused) return { state: "on-hold", ...pausedPulses(snapshot.pulsars) };
  if (protos.length === 0) return { state: "dawn" };
  const running = protos.filter((proto) => proto.status !== "stopped").length;
  if (running === 0) return { state: "night", protos: protos.length };
  return { state: "clear", running, total: protos.length };
}

/** The metric of the server nearest its ceiling in a sample: the disk first on a tie, then the memory, then the CPU. */
export function fullestMetric(sample: Sample): MetricFact {
  const { server } = sample;
  const ratio = (used: number, total: number) => (total > 0 ? used / total : 0);
  const facts: MetricFact[] = [
    { metric: "disk", share: ratio(server.diskUsed, server.diskTotal), used: server.diskUsed, total: server.diskTotal, top: null },
    {
      metric: "memory",
      share: ratio(server.memoryUsed, server.memoryTotal),
      used: server.memoryUsed,
      total: server.memoryTotal,
      top: topProto(sample, "memory"),
    },
    { metric: "cpu", share: server.cpu, used: null, total: null, top: topProto(sample, "cpu") },
  ];
  return facts.reduce((fullest, fact) => (fact.share > fullest.share ? fact : fullest));
}

/** The Proto that uses the most of the CPU or the memory of the server in a sample; null when none runs. */
function topProto(sample: Sample, metric: "cpu" | "memory"): MetricFact["top"] {
  const top = [...sample.protos].sort((a, b) => b[metric] - a[metric] || a.name.localeCompare(b.name))[0];
  if (!top || top[metric] <= 0) return null;
  if (metric === "cpu") return { proto: top.name, share: top.cpu, used: null };
  const total = sample.server.memoryTotal;
  return { proto: top.name, share: total > 0 ? top.memory / total : 0, used: top.memory };
}

/**
 * The states of a container that stopped by itself, or keeps stopping: what was never asked. A service
 * that exited with code 0 (a one-shot job that finished) counts too: the state of a Proto the Observatory
 * receives (nebula proto list --json, ProtoService) gives the state and the health of each container but
 * not its exit code, which docker compose ps has and the CLI does not pass on; the spec does not change
 * the CLI for Equinox, so an exit can not be told from a crash here.
 */
const BROKEN_STATES = ["exited", "dead", "restarting"];

/**
 * The broken services of a Proto that runs: a stopped Proto (stopped on purpose, every service with it)
 * has none. A service that was never started (created, absent) is not broken.
 */
function brokenServices(proto: Proto): string[] {
  if (proto.status === "stopped") return [];
  return proto.services
    .filter((service) => BROKEN_STATES.includes(service.state) || service.health === "unhealthy")
    .map((service) => service.name);
}

/** The most broken Proto, if any: the one with the most broken services, then the most killed by its ceiling, then by name. */
function readTurbulence(protos: Proto[]): TurbulenceFact | null {
  const broken = protos
    .map((proto) => ({ proto: proto.name, services: brokenServices(proto), kills: proto.memory?.oom_kills ?? 0 }))
    .filter((fact) => fact.services.length > 0 || fact.kills > 0)
    .sort((a, b) => b.services.length - a.services.length || b.kills - a.kills || a.proto.localeCompare(b.proto));
  const first = broken[0];
  return first ? { ...first, others: broken.length - 1 } : null;
}

/** The Proto nearest its ceiling from NEAR_MEMORY_LIMIT on, if any. */
function fullestProto(protos: Proto[]): { proto: string; used: number; limit: number } | null {
  let fullest: { proto: string; used: number; limit: number } | null = null;
  for (const proto of protos) {
    const memory = proto.memory;
    if (!memory?.limit || memory.used === null || memory.used < memory.limit * NEAR_MEMORY_LIMIT) continue;
    if (!fullest || memory.used / memory.limit > fullest.used / fullest.limit) {
      fullest = { proto: proto.name, used: memory.used, limit: memory.limit };
    }
  }
  return fullest;
}

/** The next Pulse of every Proto: the Pulsar whose schedule comes first; null while paused or without one. */
export function nextPulse(pulsars: PulsarsOverview | null): { proto: string; pulsar: string; at: number } | null {
  let next: { proto: string; pulsar: string; at: number } | null = null;
  if (!pulsars || pulsars.paused) return null;
  for (const pulsar of pulsars.pulsars) {
    const at = pulsar.next ? Date.parse(pulsar.next) : NaN;
    if (Number.isNaN(at)) continue;
    if (!next || at < next.at) next = { proto: pulsar.proto, pulsar: pulsar.name, at };
  }
  return next;
}

/**
 * The Pulses skipped since every Pulsar was paused: of each Pulsar, its newest Pulses as long as they
 * were skipped, and since when, the oldest of them. A Pulse a Pulsar of its own pause skipped counts too:
 * it did not run either.
 *
 * Limits: the global pause is a file of the CLI whose start nothing serves (PulsarsOverview.paused is a
 * boolean, and a pause-all over SSH writes no Activity), so "since" is the first Pulse it skipped, null
 * until a timer comes; and GET /api/pulsars keeps MAX_RECENT_PULSES Pulses of each Pulsar, so a pause
 * longer than that many Pulses of a Pulsar counts that many of it, and "since" is the oldest kept.
 */
export function pausedPulses(pulsars: PulsarsOverview): { skipped: number; since: number | null } {
  let skipped = 0;
  let since: number | null = null;
  for (const pulsar of pulsars.pulsars) {
    for (const pulse of pulsar.recent) {
      if (pulse.status !== "skipped") break;
      skipped++;
      const at = Date.parse(pulse.started);
      if (!Number.isNaN(at)) since = since === null ? at : Math.min(since, at);
    }
  }
  return { skipped, since };
}

/** A failed Pulse: one that ran and did not pass. A quota (Claude unavailable) and a skipped Pulse are neither. */
function failed(pulse: PulseSummary): boolean {
  return pulse.status === "failure" || pulse.status === "timeout";
}

/**
 * The failures in a row of a Pulsar, from its newest Pulse: a skipped Pulse (or one stopped by the quota
 * of Claude) neither counts nor breaks the series, a success ends it. The last failed Pulse with them.
 */
export function failureStreak(pulses: PulseSummary[]): { failures: number; last: PulseSummary | null } {
  let failures = 0;
  let last: PulseSummary | null = null;
  for (const pulse of pulses) {
    if (pulse.status === "success") break;
    if (!failed(pulse)) continue;
    failures++;
    last ??= pulse;
  }
  return { failures, last };
}

/**
 * Why a whole connection is out of reach, as GitHub last said; null when it is not, or when nothing waits on it: a
 * connection to connect again always does, the others only when a Proto depends on them. A GitHub that cannot be read
 * (GithubConnection.error) is never a cause: the last known state stays.
 */
function connectionLoss(connection: GithubConnection): ConnectionLoss | null {
  if (connection.state === "needs-key") return "needs-key";
  if (connection.protos.length === 0) return null;
  if (connection.state === "suspended") return "suspended";
  if (connection.state === "missing" || connection.state === "pending-install") return "missing";
  return connection.permissions && !("contents" in connection.permissions) ? "permissions" : null;
}

/**
 * The items of GitHub: one for a connection, which names its Protos, then one for a Proto whose connection is well, and
 * which lost its own repository. An account the owner disconnected has one while a Proto depends on it: its Protos wait
 * for it to be connected again.
 */
function readGithub(snapshot: SkySnapshot): InboxItem[] {
  const items = new Map<string, GithubConnectionItem>();
  const add = (item: Omit<GithubConnectionItem, "kind" | "id" | "since"> & { since?: number | null }) =>
    items.set(item.connection, { kind: "github-connection", id: `github-connection:${item.connection}`, since: null, ...item });
  const connections = snapshot.connections ?? [];
  // Only once the connections are read: a list that could not be read hides nothing, and invents nothing.
  const organization: InboxItem[] =
    snapshot.connections !== null && !connections.some((each) => each.managed)
      ? [{ kind: "github-organization", id: "github-organization", since: null }]
      : [];
  for (const each of connections) {
    const cause = connectionLoss(each);
    if (cause) add({ connection: each.id, account: each.account, managed: each.managed, cause, protos: each.protos, error: each.error });
  }
  for (const each of snapshot.disconnected) {
    if (each.protos.length === 0) continue;
    const since = each.disconnected_at ? Date.parse(each.disconnected_at) : null;
    add({ connection: each.id, account: each.account, managed: false, cause: "disconnected", protos: each.protos, error: null, since });
  }
  const own: GithubRepositoryItem[] = [];
  for (const { name, github_access: access } of snapshot.protos ?? []) {
    if (!access || access.state !== "lost") continue;
    const known = items.get(access.connection);
    if (access.cause === "unknown-connection") {
      if (known?.cause === "unknown-connection") known.protos.push(name);
      else if (!known) add({ connection: access.connection, account: access.account ?? access.connection, managed: false, cause: access.cause, protos: [name], error: null });
    } else if (!known && (access.cause === "repository" || access.cause === "transferred" || access.cause === "forbidden")) {
      own.push({
        kind: "github-repository",
        id: `github-repository:${name}`,
        since: access.since ? Date.parse(access.since) : null,
        proto: name,
        account: access.account ?? access.connection,
        cause: access.cause,
        manageUrl: access.cause === "repository" ? (connections.find((each) => each.id === access.connection)?.manage_url ?? null) : null,
      });
    }
  }
  return [...organization, ...items.values(), ...own];
}

/** The items of the Inbox of a snapshot, sorted: by kind (INBOX_KINDS), then the oldest first, then by subject. */
export function readInbox(snapshot: SkySnapshot): InboxItem[] {
  const items: InboxItem[] = [];
  for (const proto of snapshot.protos ?? []) {
    const request = proto.privileged_request;
    if (request) {
      items.push({ kind: "privilege-request", id: `privilege-request:${proto.name}`, since: Date.parse(request.at), proto: proto.name, request });
    }
    const memory = proto.memory;
    if (memory && memory.oom_kills > 0) {
      items.push({ kind: "memory-killed", id: `memory-killed:${proto.name}`, since: null, proto: proto.name, kills: memory.oom_kills, used: memory.used, limit: memory.limit });
    }
    if (memory?.limit && memory.used !== null && memory.used >= memory.limit * NEAR_MEMORY_LIMIT) {
      items.push({ kind: "memory-near", id: `memory-near:${proto.name}`, since: null, proto: proto.name, used: memory.used, limit: memory.limit });
    }
  }
  items.push(...readGithub(snapshot));
  for (const pulsar of snapshot.pulsars?.pulsars ?? []) {
    const { failures, last } = failureStreak(pulsar.recent);
    if (failures < FAILURE_STREAK || !last) continue;
    items.push({
      kind: "pulsar-failing",
      id: `pulsar-failing:${pulsar.proto}.${pulsar.name}`,
      since: Date.parse(last.started),
      proto: pulsar.proto,
      pulsar: pulsar.name,
      failures,
      last,
    });
  }
  for (const guest of snapshot.guests ?? []) {
    if (!hasLostAccess(guest, snapshot.now)) continue;
    items.push({ kind: "guest-lost", id: `guest-lost:${guest.email}`, since: Date.parse(guest.expiresAt!), guest });
  }
  if (snapshot.base && !snapshot.base.backups) items.push({ kind: "backups-missing", id: "backups-missing", since: null });
  if (snapshot.base && !snapshot.base.alerts) items.push({ kind: "alerts-missing", id: "alerts-missing", since: null });
  if (snapshot.recoveryKit?.stale) {
    const { configChangedAt, exportedAt } = snapshot.recoveryKit;
    items.push({ kind: "recovery-kit", id: `recovery-kit:${configChangedAt}`, since: Date.parse(configChangedAt), exportedAt });
  }
  if (snapshot.available) {
    items.push({ kind: "version-available", id: `version-available:${snapshot.available.version}`, since: null, available: snapshot.available });
  }
  return items.sort(compare);
}

/** How full a Proto near its ceiling is: the fuller first. */
function share(item: InboxItem): number {
  return item.kind === "memory-near" ? item.used / item.limit : 0;
}

/** The order of the Inbox: the kind, then the fuller Proto, then the one that waits the longest, then the key. */
function compare(a: InboxItem, b: InboxItem): number {
  return (
    INBOX_KINDS.indexOf(a.kind) - INBOX_KINDS.indexOf(b.kind) ||
    share(b) - share(a) ||
    (a.since ?? Infinity) - (b.since ?? Infinity) ||
    a.id.localeCompare(b.id)
  );
}
