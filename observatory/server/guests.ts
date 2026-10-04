import { createHash } from "node:crypto";
import {
  ACCESS_DURATIONS,
  type AccessDuration,
  type Guest,
  type GuestsState,
  isEmail,
  normalizeEmail,
} from "../shared/guests.ts";
import { instantsOf, wallClock } from "../shared/planning.ts";
import { parseGuestsState, readGuestsText } from "./guests-state.ts";

// What the Observatory changes of the Guests (ADR 0020): it writes their state file through the nebula
// CLI, then starts the sync, which alone talks to Cloudflare Access. Each change is checked here, and refused with a
// GuestRefusal that names the field of the form it is about.

/** The field of a form of the Guests a refusal is about. */
export type GuestField = "email" | "protos" | "length";

export class GuestRefusal extends Error {
  readonly field: GuestField | null;

  constructor(message: string, field: GuestField | null = null) {
    super(message);
    this.field = field;
  }
}

/** What the server of the Observatory needs to change the Guests. */
export interface GuestsOptions {
  /** The state file of the Guests, which the nebula CLI rewrites too when a Proto is deleted. */
  file: string;
  /** The email of the owner: never a Guest, it always comes in through its own policy. */
  ownerEmail: string;
  /** Starts the sync with Cloudflare Access, without waiting for it to end. */
  startSync(): Promise<void>;
}

/** A change of the state, made once every value is checked. */
export type GuestsChange = (state: GuestsState) => void;

/** A state file changed by the CLI while it was being changed is read again, this many times at most. */
const MAX_ATTEMPTS = 3;

export function readGuests(file: string): GuestsState {
  return parseGuestsState(readGuestsText(file), file);
}

/**
 * Replaces the state file with text, only if it is still the file read, of that SHA-256 ("none":
 * there was none); false when it changed meanwhile. The nebula CLI does it (nebula guests write),
 * under the lock it takes too to take a deleted Proto out of the Guests.
 */
export type GuestsWriter = (text: string, expected: string) => Promise<boolean>;

/** The exit status of nebula guests write when the file changed since it was read. */
export const GUESTS_CHANGED_STATUS = 3;

/** The SHA-256 of a state file as read, as nebula guests write expects it. */
export function digestOf(text: string | null): string {
  return text === null ? "none" : createHash("sha256").update(text).digest("hex");
}

/**
 * Changes the state file: read, changed, then written by the CLI if no one changed it meanwhile, or
 * changed again from what the CLI wrote, when it took a deleted Proto out of the Guests.
 */
export async function updateGuests(file: string, change: GuestsChange, write: GuestsWriter): Promise<GuestsState> {
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    const text = readGuestsText(file);
    const state = structuredClone(parseGuestsState(text, file));
    change(state);
    if (await write(`${JSON.stringify(state, null, 2)}\n`, digestOf(text))) return state;
  }
  throw new Error(`${file} keeps changing: try again.`);
}

/** The email of a new Guest, as Access compares it: refused when it is no email, or that of the owner. */
export function checkEmail(email: string, ownerEmail: string): string {
  const normalized = normalizeEmail(email);
  if (!isEmail(normalized)) throw new GuestRefusal(`${email.trim() || "An empty email"} is not an email address.`, "email");
  if (normalized === normalizeEmail(ownerEmail)) {
    throw new GuestRefusal(`${normalized} is the email of the owner of Nebula, who always has access: it is never a Guest.`, "email");
  }
  return normalized;
}

/** Names each once, in order: the Protos of a Guest as the state file and Activity keep them. */
export function distinct(names: string[]): string[] {
  return [...new Set(names)].sort();
}

/** The Protos given to a Guest (distinct): every one must exist. */
export function checkProtos(protos: string[], existing: string[], atLeastOne: boolean): string[] {
  const unknown = protos.filter((proto) => !existing.includes(proto));
  if (unknown.length > 0) throw new GuestRefusal(`No Proto named ${unknown.join(", ")}: see the list of the Protos.`, "protos");
  if (atLeastOne && protos.length === 0) throw new GuestRefusal("Pick at least one Proto.", "protos");
  return protos;
}

const HOUR = 60 * 60 * 1000;
const FIXED: Partial<Record<AccessDuration, number>> = { "24h": 24 * HOUR, "48h": 48 * HOUR, "1w": 7 * 24 * HOUR };
const MONTHS: Partial<Record<AccessDuration, number>> = { "1m": 1, "3m": 3 };
const WALL_TIME = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/;

/**
 * When an access of that length, from now, ends, as an ISO 8601 date; null when it is permanent. A
 * month ends on the same day and time of the wall clock of Nebula, or on the last day of a shorter
 * month; an end given as a time of that wall clock must come after now.
 */
export function expiryOf(length: unknown, now: number, timeZone: string): string | null {
  const { duration, until } = (length ?? {}) as { duration?: unknown; until?: unknown };
  if (typeof until === "string") return new Date(untilInstant(until, now, timeZone)).toISOString();
  if (!(ACCESS_DURATIONS as readonly unknown[]).includes(duration)) {
    throw new GuestRefusal(`Choose how long the access runs: ${ACCESS_DURATIONS.join(", ")}, or until a date.`, "length");
  }
  const chosen = duration as AccessDuration;
  if (chosen === "permanent") return null;
  const fixed = FIXED[chosen];
  if (fixed !== undefined) return new Date(now + fixed).toISOString();
  return new Date(addMonths(now, MONTHS[chosen]!, timeZone)).toISOString();
}

function untilInstant(until: string, now: number, timeZone: string): number {
  const match = WALL_TIME.exec(until);
  const [year, month, day, hour, minute] = (match?.slice(1) ?? []).map(Number) as number[];
  const wall = match ? Date.UTC(year!, month! - 1, day!, hour!, minute!) : NaN;
  const date = new Date(wall);
  if (Number.isNaN(wall) || date.getUTCMonth() !== month! - 1 || date.getUTCDate() !== day || hour! > 23 || minute! > 59) {
    throw new GuestRefusal(`${until} is no date and time: give them as 2026-10-12T18:00.`, "length");
  }
  const instant = instantsOf(wall, timeZone)[0];
  if (instant === undefined) throw new GuestRefusal(`${until} does not exist in ${timeZone}: the clocks skip it.`, "length");
  if (instant <= now) throw new GuestRefusal(`${until} has passed, ${timeZone} time: choose a later end.`, "length");
  return instant;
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

/** Where the Guest of that email is in the state; -1 when there is none. */
function indexOf(state: GuestsState, email: string): number {
  return state.guests.findIndex((guest) => normalizeEmail(guest.email) === normalizeEmail(email));
}

/** The Guest of that email; refused when there is none. */
export function guestOf(state: GuestsState, email: string): Guest {
  const guest = state.guests[indexOf(state, email)];
  if (!guest) throw new GuestRefusal(`${email} is not a Guest: it may have been removed.`);
  return guest;
}

export function invite(email: string, protos: string[], expiresAt: string | null): GuestsChange {
  return (state) => {
    if (indexOf(state, email) >= 0) {
      throw new GuestRefusal(`${email} is a Guest already: extend its access or change its Protos.`, "email");
    }
    state.guests.push({ email, protos, expiresAt });
  };
}

export function extend(email: string, expiresAt: string | null): GuestsChange {
  return (state) => {
    guestOf(state, email).expiresAt = expiresAt;
  };
}

export function setProtos(email: string, protos: string[]): GuestsChange {
  return (state) => {
    guestOf(state, email).protos = protos;
  };
}

export function remove(email: string): GuestsChange {
  return (state) => {
    state.guests.splice(state.guests.indexOf(guestOf(state, email)), 1);
  };
}

/** Whether the Guests of a Proto pass the second factor of Access too, as the owner does. */
export function requireMfa(proto: string, required: boolean): GuestsChange {
  return (state) => {
    state.protos[proto] = { ...state.protos[proto], requireMfa: required };
  };
}
