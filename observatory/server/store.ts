import { createHash, randomBytes, timingSafeEqual } from "node:crypto";
import { DatabaseSync } from "node:sqlite";
import type { ConnectionStart } from "../shared/github.ts";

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
  /**
   * Ends every session when the password is not the one of the previous start (sudo nebula configure password
   * observatory): a Device logged in with the old password logs in again. The first start keeps them, having nothing
   * to compare with. Returns whether sessions were ended.
   */
  endSessionsOfAnotherPassword(passwordDigest: string): boolean;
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
  /**
   * Keeps a GitHub connection started by a session, until it expires: a random state, that GitHub gives back with its
   * code, is worth one return, of that session alone. A new one of the same id replaces it.
   */
  keepGithubStart(start: GithubStart, sessionId: string, expiresAt: number, now: number): void;
  /** The start of that id, its state included, for its session alone; null once used, expired or of another session. */
  githubStart(id: string, sessionId: string, now: number): (GithubStart & { state: string }) | null;
  /** The start of that state, used up; null for one that is unknown, used, expired or of another session. */
  takeGithubStart(state: string, sessionId: string, now: number): GithubStart | null;
  close(): void;
}

/** A GitHub connection started, as nebula github connection start gave it. */
export type GithubStart = Pick<ConnectionStart, "id" | "account" | "action" | "manifest">;

/** When the configuration of Claude last changed, in milliseconds since the epoch: globally, and of each Proto. */
export interface ConfigChanges {
  global: number | null;
  protos: Record<string, number>;
}

/** The scope of the global changes in the database: never the name of a Proto. */
const GLOBAL_SCOPE = "";

type StartRow = Omit<GithubStart, "manifest"> & { manifest: string };

function startOf({ id, account, action, manifest }: StartRow): GithubStart {
  return { id, account, action, manifest: JSON.parse(manifest) as GithubStart["manifest"] };
}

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
    CREATE TABLE IF NOT EXISTS github_starts (
      state TEXT PRIMARY KEY,
      session_id TEXT NOT NULL,
      id TEXT NOT NULL,
      account TEXT NOT NULL,
      action TEXT NOT NULL,
      manifest TEXT NOT NULL,
      expires_at INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS config_changes (scope TEXT PRIMARY KEY, at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS password (id INTEGER PRIMARY KEY CHECK (id = 1), digest TEXT NOT NULL);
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
  const deleteOldStarts = db.prepare("DELETE FROM github_starts WHERE expires_at <= ? OR id = ?");
  const insertStart = db.prepare("INSERT INTO github_starts (state, session_id, id, account, action, manifest, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)");
  const selectStart = db.prepare("SELECT state, id, account, action, manifest FROM github_starts WHERE id = ? AND session_id = ? AND expires_at > ?");
  // Deleted as it is read: two returns with the same state never both have it.
  const takeStart = db.prepare("DELETE FROM github_starts WHERE state = ? AND session_id = ? RETURNING id, account, action, manifest, expires_at");
  const deleteStarts = db.prepare("DELETE FROM github_starts WHERE session_id = ?");
  const deleteAllStarts = db.prepare("DELETE FROM github_starts");
  const selectChanges = db.prepare("SELECT scope, at FROM config_changes");
  // The SHA-256 of the digest of the password the sessions were opened with, never the digest itself.
  const selectPassword = db.prepare("SELECT digest FROM password WHERE id = 1");
  const upsertPassword = db.prepare(
    "INSERT INTO password (id, digest) VALUES (1, ?) ON CONFLICT (id) DO UPDATE SET digest = excluded.digest",
  );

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
      deleteStarts.run(id);
    },
    deleteAllSessions() {
      deleteAll.run();
      deleteAllStarts.run();
    },
    endSessionsOfAnotherPassword(passwordDigest) {
      const current = digest(passwordDigest);
      const row = selectPassword.get() as { digest: string } | undefined;
      if (row?.digest === current) return false;
      if (row) {
        deleteAll.run();
        deleteAllStarts.run();
      }
      upsertPassword.run(current);
      return row !== undefined;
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
    keepGithubStart(start, sessionId, expiresAt, now) {
      deleteOldStarts.run(now, start.id);
      insertStart.run(randomToken(), sessionId, start.id, start.account, start.action, JSON.stringify(start.manifest), expiresAt);
    },
    githubStart(id, sessionId, now) {
      const row = selectStart.get(id, sessionId, now) as (StartRow & { state: string }) | undefined;
      return row ? { ...startOf(row), state: row.state } : null;
    },
    takeGithubStart(state, sessionId, now) {
      const row = takeStart.get(state, sessionId) as (StartRow & { expires_at: number }) | undefined;
      return row && row.expires_at > now ? startOf(row) : null;
    },
    close() {
      db.close();
    },
  };
}
