// Shared by the server and the interface: the Guests (CONTEXT.md, ADR 0020), as the state file of the
// server holds them. That file is the source of truth: the sync with Cloudflare Access reads it and
// never writes it. Fields may be added, never renamed nor removed: the nebula CLI rewrites it too, to
// take a deleted Proto out of the Guests, and keeps what it does not know.

import { instantsOf, wallClock } from "./planning.ts";

/** An email invited on the Previews of some Protos, until a date or for good. */
export interface Guest {
  /** In lowercase: Cloudflare Access compares them so. */
  email: string;
  /** The names of the Protos whose Previews it opens. A deleted Proto leaves this list. */
  protos: string[];
  /** When its access ends, as an ISO 8601 date; null for a permanent access. */
  expiresAt: string | null;
}

/** The setting of a Proto shared with Guests. */
export interface ProtoSharing {
  /** Whether its Guests pass the second factor of Access too, as the owner does. */
  requireMfa: boolean;
}

export interface GuestsState {
  guests: Guest[];
  /** The settings of the Protos, by name; a Proto absent from it does not require MFA. */
  protos: Record<string, ProtoSharing>;
}

export const EMPTY_GUESTS_STATE: GuestsState = { guests: [], protos: {} };

/** An email as Access compares it: trimmed, in lowercase. */
export function normalizeEmail(email: string): string {
  return email.trim().toLowerCase();
}

/** Whether the access of the Guest still runs at that time: permanent, or before its end. */
export function isActive(guest: Guest, now: number): boolean {
  return guest.expiresAt === null || Date.parse(guest.expiresAt) > now;
}

/** The lengths of an access the Observatory offers, from the invitation or, to extend it, from now. */
export const ACCESS_DURATIONS = ["24h", "48h", "1w", "1m", "3m", "permanent"] as const;
export type AccessDuration = (typeof ACCESS_DURATIONS)[number];
export const DEFAULT_ACCESS_DURATION: AccessDuration = "1w";

const HOUR = 60 * 60 * 1000;
const FIXED: Partial<Record<AccessDuration, number>> = { "24h": 24 * HOUR, "48h": 48 * HOUR, "1w": 7 * 24 * HOUR };
const MONTHS: Partial<Record<AccessDuration, number>> = { "1m": 1, "3m": 3 };

/**
 * When an access of that length, from now, ends, in milliseconds; null when it is permanent. A month
 * ends on the same day and time of the wall clock of Nebula, or on the last day of a shorter month.
 * The server writes this end; the invitation panel tells it before it is confirmed.
 */
export function durationEnd(duration: AccessDuration, now: number, timeZone: string): number | null {
  if (duration === "permanent") return null;
  const fixed = FIXED[duration];
  if (fixed !== undefined) return now + fixed;
  return addMonths(now, MONTHS[duration]!, timeZone);
}

function addMonths(now: number, months: number, timeZone: string): number {
  const wall = new Date(wallClock(now, timeZone));
  const year = wall.getUTCFullYear();
  const month = wall.getUTCMonth() + months;
  const lastDay = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const target = Date.UTC(year, month, Math.min(wall.getUTCDate(), lastDay), wall.getUTCHours(), wall.getUTCMinutes(), wall.getUTCSeconds());
  // A time the clocks skip that day: the same offset as now.
  return instantsOf(target, timeZone)[0] ?? target - (wall.getTime() - now);
}

/**
 * How long an access runs: one of ACCESS_DURATIONS, or until a time of the wall clock of Nebula,
 * "2026-10-12T18:00", in its time zone.
 */
export type AccessLength = { duration: AccessDuration } | { until: string };

/** What the Observatory shows of the Guests: the state file, and the email of the owner, never a Guest. */
export interface GuestsView extends GuestsState {
  ownerEmail: string;
}

/** Whether it reads as an email: one @, a domain with a dot, no space. Access judges the rest. */
export function isEmail(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@.]+$/.test(email) && email.length <= 254;
}

/** An expired Guest that still has Protos: it opens none of them until its access is extended. */
export function hasLostAccess(guest: Guest, now: number): boolean {
  return !isActive(guest, now) && guest.protos.length > 0;
}
