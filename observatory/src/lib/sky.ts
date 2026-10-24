import { hasLostAccess, type Guest } from "../../shared/guests.ts";
import type { Sample } from "../../shared/metrics.ts";
import { NEAR_MEMORY_LIMIT, type PrivilegeRequest, type Proto } from "../../shared/protos.ts";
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
// The headline (#201) and the bars of the sky (#202) are read from the same snapshot, beside the Inbox.

/** What the Observatory knows of Nebula at one time; null for what is not read yet. */
export interface SkySnapshot {
  /** Milliseconds since the epoch: the ages and the ends of the accesses are counted from it. */
  now: number;
  /** The last sample of the server, its time and the error of Docker if any; null before the first. */
  sample: Sample | null;
  /** The Protos, live, with their state, their services, their memory and their ceiling. */
  protos: Proto[] | null;
  /** The Pulsars of every Proto with their recent Pulses, and the global pause (GET /api/pulsars). */
  pulsars: PulsarsOverview | null;
  /** The Guests, as their state file holds them. */
  guests: Guest[] | null;
}

/**
 * The kinds of items of the Inbox, from the most serious to the least: a Proto that lost a container to
 * its ceiling (it broke), a request for a Privileged Proto (a session waits on the owner), a Proto near
 * its ceiling (it is about to break), a Pulsar that keeps failing, a Guest whose access ended.
 */
export const INBOX_KINDS = ["memory-killed", "privilege-request", "memory-near", "pulsar-failing", "guest-lost"] as const;
export type InboxKind = (typeof INBOX_KINDS)[number];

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

export type InboxItem = PrivilegeRequestItem | MemoryNearItem | MemoryKilledItem | PulsarFailingItem | GuestLostItem;

/** What the sky gives of a snapshot. The headline (#201) joins the Inbox here. */
export interface Sky {
  /** Sorted from the most serious to the least. */
  inbox: InboxItem[];
}

/** The sky of a snapshot. */
export function readSky(snapshot: SkySnapshot): Sky {
  return { inbox: readInbox(snapshot) };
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
