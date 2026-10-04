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
  // The sync of the Guests writes in it too, from its own process: a write waits for the other.
  db.exec(`
    PRAGMA journal_mode = WAL;
    PRAGMA busy_timeout = 5000;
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
  // Added after the first journals were written: the volumes of an action on them, as a JSON array,
  // the Pulsar of an action on one, and the Guest of an entry of the sync of the Guests.
  const columns = db.prepare("SELECT name FROM pragma_table_info('activity')").all() as { name: string }[];
  for (const column of ["volumes", "pulsar", "guest"]) {
    if (!columns.some((existing) => existing.name === column)) db.exec(`ALTER TABLE activity ADD COLUMN ${column} TEXT`);
  }

  const insert = db.prepare(
    "INSERT INTO activity (at, action, proto, service, volumes, pulsar, guest, result, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
  );
  const purge = db.prepare("DELETE FROM activity WHERE at < ?");
  const select = db.prepare(
    "SELECT id, at, action, proto, service, volumes, pulsar, guest, result, error FROM activity ORDER BY at DESC, id DESC LIMIT ?",
  );

  return {
    record(entry) {
      purge.run(entry.at - ACTIVITY_RETENTION_MS);
      const volumes = entry.volumes ? JSON.stringify(entry.volumes) : null;
      const pulsar = entry.pulsar ?? null;
      const guest = entry.guest ?? null;
      const { id } = insert.get(entry.at, entry.action, entry.proto, entry.service, volumes, pulsar, guest, entry.result, entry.error) as {
        id: number;
      };
      return { id, ...entry };
    },
    list(now) {
      purge.run(now - ACTIVITY_RETENTION_MS);
      const rows = select.all(MAX_ENTRIES) as unknown as (Omit<ActivityEntry, "volumes" | "pulsar" | "guest"> & {
        volumes: string | null;
        pulsar: string | null;
        guest: string | null;
      })[];
      // Each absent when the action has none, as ActionTarget has it.
      return rows.map(({ volumes, pulsar, guest, ...entry }) => ({
        ...entry,
        ...(volumes === null ? {} : { volumes: JSON.parse(volumes) as string[] }),
        ...(pulsar === null ? {} : { pulsar }),
        ...(guest === null ? {} : { guest }),
      }));
    },
    close() {
      db.close();
    },
  };
}
