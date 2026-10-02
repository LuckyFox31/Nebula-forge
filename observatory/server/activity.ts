import { DatabaseSync } from "node:sqlite";
import type { ActivityEntry } from "../shared/activity.ts";

/** Actions older than this are purged: a useful trace, that does not grow without end (spec #42). */
export const ACTIVITY_RETENTION_MS = 90 * 24 * 60 * 60 * 1000;
/** The most entries the journal gives at once, newest first. */
const MAX_ENTRIES = 1000;

export interface ActivityStore {
  /** Writes an action in the journal, and purges those older than ACTIVITY_RETENTION_MS before it. */
  record(entry: Omit<ActivityEntry, "id">): ActivityEntry;
  /** The actions of the last ACTIVITY_RETENTION_MS, newest first; older ones are purged. */
  list(now: number): ActivityEntry[];
  close(): void;
}

/** The journal Activity: its own database, next to that of the sessions, never backed up. */
export function openActivityStore(path: string): ActivityStore {
  const db = new DatabaseSync(path);
  db.exec(`
    PRAGMA journal_mode = WAL;
    CREATE TABLE IF NOT EXISTS activity (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      at INTEGER NOT NULL,
      action TEXT NOT NULL,
      proto TEXT,
      service TEXT,
      result TEXT NOT NULL,
      error TEXT
    );
    CREATE INDEX IF NOT EXISTS activity_by_time ON activity (at);
  `);

  const insert = db.prepare(
    "INSERT INTO activity (at, action, proto, service, result, error) VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
  );
  const purge = db.prepare("DELETE FROM activity WHERE at < ?");
  const select = db.prepare(
    "SELECT id, at, action, proto, service, result, error FROM activity ORDER BY at DESC, id DESC LIMIT ?",
  );

  return {
    record(entry) {
      purge.run(entry.at - ACTIVITY_RETENTION_MS);
      const { id } = insert.get(entry.at, entry.action, entry.proto, entry.service, entry.result, entry.error) as {
        id: number;
      };
      return { id, ...entry };
    },
    list(now) {
      purge.run(now - ACTIVITY_RETENTION_MS);
      return select.all(MAX_ENTRIES) as unknown as ActivityEntry[];
    },
    close() {
      db.close();
    },
  };
}
