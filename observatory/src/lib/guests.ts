import { type Guest, isActive } from "../../shared/guests";
import { currentLocale, i18n } from "@/i18n";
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

/** The year of an instant in a time zone. */
function yearOf(at: number, timeZone: string): string {
  return new Date(at).toLocaleString("en", { year: "numeric", timeZone });
}

/**
 * A moment of an access, short as the page Guests shows it, in the time zone of Nebula: "Fri 30 Oct,
 * 21:42", with the year when it is not the current one.
 */
export function formatAccessMoment(at: number, timeZone: string, now: number): string {
  return new Date(at).toLocaleString(currentLocale(), {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: yearOf(at, timeZone) === yearOf(now, timeZone) ? undefined : "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone,
  });
}

/** The end of an access on the page Guests: "Fri 30 Oct, 21:42", or "No end". */
export function guestEndShort(guest: Guest, timeZone: string | null, now: number): string {
  return guest.expiresAt === null ? i18n.global.t("guests.never") : formatAccessMoment(Date.parse(guest.expiresAt), timeZone ?? "UTC", now);
}

/** The line under a Guest on the timeline: "ends in 7 days · shop", "permanent · atlas, shop". */
export function guestNote(guest: Guest, now: number): string {
  const { t } = i18n.global;
  const when = guest.expiresAt === null ? t("guestsPage.permanent") : guestEndRelative(guest, now);
  return t("guestsPage.note", { when, protos: guest.protos.length > 0 ? guest.protos.join(", ") : t("guests.noProtoLeft") });
}

/** Names joined as a sentence says them: "shop", "shop and sketch", "atlas, shop and sketch". */
export function listOf(names: string[]): string {
  return new Intl.ListFormat(currentLocale(), { style: "long", type: "conjunction" }).format(names);
}
