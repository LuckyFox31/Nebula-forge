import { readFileSync } from "node:fs";
import type { AvailableVersion, BaseParts } from "../shared/account.ts";

/** Where Ansible writes the installed version of Nebula, one for the CLI, the warden and the Observatory (ADR 0040). */
export const VERSION_FILE = "/etc/nebula/version";

/**
 * What the Observatory may know of the base of the server, written by the Forge as root, readable by all, never a
 * secret (forge/nebula_forge/status.py). The check of a new version (nebula update --check, once a day, and each
 * sudo nebula update) notes there the version sudo nebula update would propose; the Observatory only says it.
 */
export const FORGE_STATUS_FILE = "/etc/nebula/forge-status.json";

/** The address of the notes of a version: only the releases of Nebula itself. */
const RELEASES = "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v";
const VERSION = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-rc\.(0|[1-9][0-9]*))?$/;

/** The installed version of Nebula, read again at each call: an update changes it without restarting the Observatory. */
export function readVersion(file: string = VERSION_FILE): string | null {
  try {
    return readFileSync(file, "utf8").trim() || null;
  } catch {
    return null;
  }
}

/**
 * The version sudo nebula update would propose, as the Forge last noted it; null when there is none, when the status
 * is missing or not one, or when it is the version installed. Read again at each call: the check and the update
 * change it without restarting the Observatory.
 */
export function readAvailable(file: string = FORGE_STATUS_FILE, installed: string | null = null): AvailableVersion | null {
  let status: unknown;
  try {
    status = JSON.parse(readFileSync(file, "utf8"));
  } catch {
    return null;
  }
  if (!isObject(status) || status.forge_status !== 1 || !isObject(status.update)) return null;
  const { available, checked_at: checkedAt } = status.update;
  if (!isObject(available)) return null;
  const { version, major, prerelease } = available;
  if (typeof version !== "string" || !VERSION.test(version) || version === installed) return null;
  return {
    version,
    major: major === true,
    prerelease: prerelease === true,
    url: `${RELEASES}${version}`,
    checkedAt: typeof checkedAt === "string" ? checkedAt : null,
  };
}

/**
 * Whether the backups and the alerts are set up, as the Forge last noted it (forge/nebula_forge/status.py, base_parts);
 * null when the status is missing, not one, or says nothing of them: then the Inbox reminds nothing. Read again at each
 * call: sudo nebula configure changes it without restarting the Observatory.
 */
export function readBaseParts(file: string = FORGE_STATUS_FILE): BaseParts | null {
  let status: unknown;
  try {
    status = JSON.parse(readFileSync(file, "utf8"));
  } catch {
    return null;
  }
  if (!isObject(status) || status.forge_status !== 1) return null;
  const { backups, alerts } = status;
  if (!isObject(backups) || !isObject(alerts) || typeof backups.configured !== "boolean" || typeof alerts.configured !== "boolean") {
    return null;
  }
  return { backups: backups.configured, alerts: alerts.configured };
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
