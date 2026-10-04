import { type Guest, isActive } from "../../shared/guests";
import { i18n } from "@/i18n";
import { formatMoment, formatRelative } from "@/lib/format";

// How the interface tells the access of a Guest: its status, and its end in the time zone of Nebula.

/** Active, permanent or before its end; expired otherwise, until it is extended or removed. */
export function guestStatus(guest: Guest, now: number): "active" | "expired" {
  return isActive(guest, now) ? "active" : "expired";
}

/** Its end, in the time zone of Nebula: "12 Oct 2026, 18:30", or "No end". */
export function guestEnd(guest: Guest, timeZone: string | null): string {
  return guest.expiresAt === null ? i18n.global.t("guests.never") : formatMoment(guest.expiresAt, timeZone ?? undefined);
}

/** How far its end is: "ends in 5 hours", "ended 2 days ago"; empty for a permanent access. */
export function guestEndRelative(guest: Guest, now: number): string {
  if (guest.expiresAt === null) return "";
  const end = Date.parse(guest.expiresAt);
  return i18n.global.t(end > now ? "guests.endsIn" : "guests.endedAgo", { time: formatRelative(end, now) });
}
