import { createHash, randomBytes, timingSafeEqual } from "node:crypto";
import { DatabaseSync } from "node:sqlite";

export const SESSION_LIFETIME_MS = 7 * 24 * 60 * 60 * 1000;

export interface Session {
  id: string;
  csrfToken: string;
}

export interface Store {
  /** Opens a session: the token goes to the cookie, only its digest stays in the database. */
  createSession(now: number): { token: string; csrfToken: string };
  /** The session of a token, if still valid. It then lasts SESSION_LIFETIME_MS more (sliding). */
  touchSession(token: string, now: number): Session | null;
  /** Whether a session is still valid, without making it last longer. */
  hasSession(id: string, now: number): boolean;
  deleteSession(id: string): void;
  deleteAllSessions(): void;
  /** Counts a login attempt from an address as failed, until clearFailures(): attempts made at the same time count too. */
  recordFailure(address: string, now: number): void;
  /** The failed attempts of an address since a time, oldest first. */
  failuresSince(address: string, since: number): number[];
  clearFailures(address: string): void;
  /**
   * Notes a change of the configuration of Claude, global (proto null) or of a Proto: the sessions
   * started before it must restart to read it.
   */
  noteConfigChange(proto: string | null, at: number): void;
  /** The last change of the configuration of Claude, globally and of each Proto. */
  configChanges(): ConfigChanges;
  close(): void;
}

/** When the configuration of Claude last changed, in milliseconds since the epoch: globally, and of each Proto. */
export interface ConfigChanges {
  global: number | null;
  protos: Record<string, number>;
}

/** The scope of the global changes in the database: never the name of a Proto. */
const GLOBAL_SCOPE = "";

function digest(token: string): string {
  return createHash("sha256").update(token).digest("hex");
}

function randomToken(): string {
  return randomBytes(32).toString("base64url");
}

export function sameToken(a: string, b: string): boolean {
  const left = Buffer.from(a);
  const right = Buffer.from(b);
  return left.length === right.length && timingSafeEqual(left, right);
}

export function openStore(path: string): Store {
  const db = new DatabaseSync(path);
  db.exec(`
    PRAGMA journal_mode = WAL;
    CREATE TABLE IF NOT EXISTS sessions (
      id TEXT PRIMARY KEY,
      csrf_token TEXT NOT NULL,
      created_at INTEGER NOT NULL,
      expires_at INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS login_failures (address TEXT NOT NULL, at INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS login_failures_by_address ON login_failures (address, at);
    CREATE TABLE IF NOT EXISTS config_changes (scope TEXT PRIMARY KEY, at INTEGER NOT NULL);
  `);

  const insertSession = db.prepare("INSERT INTO sessions (id, csrf_token, created_at, expires_at) VALUES (?, ?, ?, ?)");
  const deleteExpired = db.prepare("DELETE FROM sessions WHERE expires_at <= ?");
  const selectSession = db.prepare("SELECT csrf_token FROM sessions WHERE id = ? AND expires_at > ?");
  const extendSession = db.prepare("UPDATE sessions SET expires_at = ? WHERE id = ?");
  const deleteOne = db.prepare("DELETE FROM sessions WHERE id = ?");
  const deleteAll = db.prepare("DELETE FROM sessions");
  const insertFailure = db.prepare("INSERT INTO login_failures (address, at) VALUES (?, ?)");
  const selectFailures = db.prepare("SELECT at FROM login_failures WHERE address = ? AND at > ? ORDER BY at");
  const deleteFailures = db.prepare("DELETE FROM login_failures WHERE address = ?");
  const deleteOldFailures = db.prepare("DELETE FROM login_failures WHERE at <= ?");
  const upsertChange = db.prepare(
    "INSERT INTO config_changes (scope, at) VALUES (?, ?) ON CONFLICT (scope) DO UPDATE SET at = max(at, excluded.at)",
  );
  const selectChanges = db.prepare("SELECT scope, at FROM config_changes");

  return {
    createSession(now) {
      deleteExpired.run(now);
      const token = randomToken();
      const csrfToken = randomToken();
      insertSession.run(digest(token), csrfToken, now, now + SESSION_LIFETIME_MS);
      return { token, csrfToken };
    },
    touchSession(token, now) {
      const id = digest(token);
      const row = selectSession.get(id, now) as { csrf_token: string } | undefined;
      if (!row) return null;
      extendSession.run(now + SESSION_LIFETIME_MS, id);
      return { id, csrfToken: row.csrf_token };
    },
    hasSession(id, now) {
      return selectSession.get(id, now) !== undefined;
    },
    deleteSession(id) {
      deleteOne.run(id);
    },
    deleteAllSessions() {
      deleteAll.run();
    },
    recordFailure(address, now) {
      insertFailure.run(address, now);
    },
    failuresSince(address, since) {
      // Older failures no longer count, for any address.
      deleteOldFailures.run(since);
      return (selectFailures.all(address, since) as { at: number }[]).map((row) => row.at);
    },
    clearFailures(address) {
      deleteFailures.run(address);
    },
    noteConfigChange(proto, at) {
      upsertChange.run(proto ?? GLOBAL_SCOPE, at);
    },
    configChanges() {
      const changes: ConfigChanges = { global: null, protos: {} };
      for (const { scope, at } of selectChanges.all() as { scope: string; at: number }[]) {
        if (scope === GLOBAL_SCOPE) changes.global = at;
        else changes.protos[scope] = at;
      }
      return changes;
    },
    close() {
      db.close();
    },
  };
}
