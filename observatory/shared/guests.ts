// Shared by the server and the interface: the Guests (CONTEXT.md, ADR 0020), as the state file of the
// server holds them. That file is the source of truth: the sync with Cloudflare Access reads it and
// never writes it. Fields may be added, never renamed nor removed: the nebula CLI rewrites it too, to
// take a deleted Proto out of the Guests, and keeps what it does not know.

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
