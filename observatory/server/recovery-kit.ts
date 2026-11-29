import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import type { RecoveryKitStatus } from "../shared/account.ts";

/**
 * The Recovery Kit against the configuration, from /etc/nebula/forge-status.json (forge/nebula_forge/status.py): the
 * Forge notes there when the configuration last changed (config_changed_at), and, once the owner downloaded a kit, when
 * it was made, the date of the configuration it holds and the fingerprint of the GitHub connections it holds
 * (recovery_kit). A kit is stale while that date differs from the one of the configuration, while its connections
 * differ from those of the server (one added, connected again by another App, or removed from Account since), or
 * missing while there is none. Read again at each call: sudo nebula export, sudo nebula configure and the connections
 * change it without restarting the Observatory. null when the status does not say.
 *
 * connections is the fingerprint of the connections of the server as they are (connectionsFingerprint); null when it
 * cannot be told, and then the connections alone never make a kit stale. A kit noted without a fingerprint was made
 * before the kit held the entries of its connections: it is stale.
 */
export function readRecoveryKit(file: string, connections: () => string | null = () => null): RecoveryKitStatus | null {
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
  const held = typeof kit.connections_fingerprint === "string" ? kit.connections_fingerprint : null;
  const current = held === null ? null : connections();
  const connectionsChanged = held === null || (current !== null && current !== held);
  return { configChangedAt, exportedAt: kit.exported_at, stale: kit.config_changed_at !== configChangedAt || connectionsChanged };
}

/** The ids of the keys of the GitHub Apps, as the CLI names them (connection-keys/<id>.pem), as recovery.py reads them. */
const CONNECTION_ID = /^[A-Za-z0-9_-]{1,64}$/;

/**
 * The fingerprint of the GitHub connections a Recovery Kit made now would hold, as recovery.connections_fingerprint
 * computes it at the export: the SHA-256 of the ids of the keys in keysDir (their names alone: a key is never read
 * here), each with the App of its entry in connectionsFile, in order. null when the connections cannot be read.
 */
export function connectionsFingerprint(connectionsFile: string, keysDir: string): string | null {
  let names: string[];
  try {
    names = readdirSync(keysDir, { withFileTypes: true })
      .filter((entry) => entry.isFile() && entry.name.endsWith(".pem"))
      .map((entry) => entry.name.slice(0, -".pem".length))
      .filter((name) => CONNECTION_ID.test(name));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") return null;
    names = [];
  }
  let entries: Record<string, unknown> = {};
  try {
    const state: unknown = JSON.parse(readFileSync(connectionsFile, "utf8"));
    if (!isObject(state)) return null;
    if (state.connections !== undefined) {
      if (!isObject(state.connections)) return null;
      entries = state.connections;
    }
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") return null;
  }
  const held = names
    .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0))
    .map((name) => {
      const entry = entries[name];
      const app = isObject(entry) && entry.app_id !== undefined && entry.app_id !== null ? String(entry.app_id) : null;
      return [name, app];
    });
  return createHash("sha256").update(JSON.stringify(held)).digest("hex");
}

function isDate(value: unknown): value is string {
  return typeof value === "string" && !Number.isNaN(Date.parse(value));
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
