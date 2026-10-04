import { readFileSync } from "node:fs";
import { EMPTY_GUESTS_STATE, type Guest, type GuestsState, type ProtoSharing } from "../shared/guests.ts";

// The state file of the Guests (shared/guests.ts): the source of truth, backed up by restic.

/** The text of the state file; null when there is none yet, as before the first Guest. */
export function readGuestsText(path: string): string | null {
  try {
    return readFileSync(path, "utf8");
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") return null;
    throw error;
  }
}

/** The Guests a state file holds. Anything it cannot read stops here, before the sync cuts anyone. */
export function parseGuestsState(text: string | null, path: string): GuestsState {
  if (text === null) return EMPTY_GUESTS_STATE;
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch (error) {
    throw new Error(`${path} is not JSON: ${error instanceof Error ? error.message : String(error)}`);
  }
  const state = value as { guests?: unknown; protos?: unknown } | null;
  if (state === null || typeof state !== "object" || !Array.isArray(state.guests) || !isRecord(state.protos)) {
    throw new Error(`${path} must hold guests, a list, and protos, an object`);
  }
  state.guests.forEach((guest, index) => {
    if (!isGuest(guest)) {
      throw new Error(`${path}: guest ${index + 1} must have an email, a list of protos and expiresAt, a date or null`);
    }
  });
  for (const [name, sharing] of Object.entries(state.protos)) {
    if (!isRecord(sharing) || typeof (sharing as Partial<ProtoSharing>).requireMfa !== "boolean") {
      throw new Error(`${path}: the Proto ${name} must have requireMfa, true or false`);
    }
  }
  return state as GuestsState;
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isGuest(value: unknown): value is Guest {
  if (!isRecord(value)) return false;
  const { email, protos, expiresAt } = value;
  return (
    typeof email === "string" &&
    Array.isArray(protos) &&
    protos.every((proto) => typeof proto === "string") &&
    (expiresAt === null || (typeof expiresAt === "string" && !Number.isNaN(Date.parse(expiresAt))))
  );
}
