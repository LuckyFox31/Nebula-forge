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
  deleteSession(id: string): void;
  deleteAllSessions(): void;
  /** Counts a login attempt as failed, until clearFailures(): attempts made at the same time count too. */
  recordFailure(now: number): void;
  /** The failed attempts since a time, oldest first. */
  failuresSince(since: number): number[];
  clearFailures(): void;
  close(): void;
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
    CREATE TABLE IF NOT EXISTS login_failures (at INTEGER NOT NULL);
  `);

  const insertSession = db.prepare("INSERT INTO sessions (id, csrf_token, created_at, expires_at) VALUES (?, ?, ?, ?)");
  const deleteExpired = db.prepare("DELETE FROM sessions WHERE expires_at <= ?");
  const selectSession = db.prepare("SELECT csrf_token FROM sessions WHERE id = ? AND expires_at > ?");
  const extendSession = db.prepare("UPDATE sessions SET expires_at = ? WHERE id = ?");
  const deleteOne = db.prepare("DELETE FROM sessions WHERE id = ?");
  const deleteAll = db.prepare("DELETE FROM sessions");
  const insertFailure = db.prepare("INSERT INTO login_failures (at) VALUES (?)");
  const selectFailures = db.prepare("SELECT at FROM login_failures WHERE at > ? ORDER BY at");
  const deleteFailures = db.prepare("DELETE FROM login_failures");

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
    deleteSession(id) {
      deleteOne.run(id);
    },
    deleteAllSessions() {
      deleteAll.run();
    },
    recordFailure(now) {
      insertFailure.run(now);
    },
    failuresSince(since) {
      return (selectFailures.all(since) as { at: number }[]).map((row) => row.at);
    },
    clearFailures() {
      deleteFailures.run();
    },
    close() {
      db.close();
    },
  };
}
