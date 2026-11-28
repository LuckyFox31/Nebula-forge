import { readFileSync } from "node:fs";
import type { RecoveryKitStatus } from "../shared/account.ts";

/**
 * The Recovery Kit against the configuration, from /etc/nebula/forge-status.json (forge/nebula_forge/status.py): the
 * Forge notes there when the configuration last changed (config_changed_at), and, once the owner downloaded a kit, when
 * it was made and the date of the configuration it holds (recovery_kit). A kit is stale while that date differs from
 * the one of the configuration, or missing while there is none. Read again at each call: sudo nebula export and sudo
 * nebula configure change it without restarting the Observatory. null when the status does not say.
 */
export function readRecoveryKit(file: string): RecoveryKitStatus | null {
  let status: unknown;
  try {
    status = JSON.parse(readFileSync(file, "utf8"));
  } catch {
    return null;
  }
  if (!isObject(status) || status.forge_status !== 1 || !isDate(status.config_changed_at)) return null;
  const configChangedAt = status.config_changed_at;
  const kit = status.recovery_kit;
  if (!isObject(kit) || !isDate(kit.exported_at) || !isDate(kit.config_changed_at)) {
    return { configChangedAt, exportedAt: null, stale: true };
  }
  return { configChangedAt, exportedAt: kit.exported_at, stale: kit.config_changed_at !== configChangedAt };
}

function isDate(value: unknown): value is string {
  return typeof value === "string" && !Number.isNaN(Date.parse(value));
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
