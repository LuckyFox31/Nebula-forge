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
  // the Pulsar of an action on one, the Guest of an action on one, the Protos it was given, as a
  // JSON array, the Skills of an action on them, as a JSON array, the source they came from, the MCP
  // server of an action on one, and the plugin or the marketplace of an action on one.
  const columns = db.prepare("SELECT name FROM pragma_table_info('activity')").all() as { name: string }[];
  for (const column of ["volumes", "pulsar", "guest", "protos", "skills", "source", "mcp", "plugin", "marketplace"]) {
    if (!columns.some((existing) => existing.name === column)) db.exec(`ALTER TABLE activity ADD COLUMN ${column} TEXT`);
  }

  const insert = db.prepare(
    "INSERT INTO activity (at, action, proto, service, volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, result, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
  );
  const purge = db.prepare("DELETE FROM activity WHERE at < ?");
  const select = db.prepare(
    "SELECT id, at, action, proto, service, volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, result, error FROM activity ORDER BY at DESC, id DESC LIMIT ?",
  );

  return {
    record(entry) {
      purge.run(entry.at - ACTIVITY_RETENTION_MS);
      const volumes = entry.volumes ? JSON.stringify(entry.volumes) : null;
      const pulsar = entry.pulsar ?? null;
      const guest = entry.guest ?? null;
      const protos = entry.protos ? JSON.stringify(entry.protos) : null;
      const skills = entry.skills ? JSON.stringify(entry.skills) : null;
      const source = entry.source ?? null;
      const mcp = entry.mcp ?? null;
      const plugin = entry.plugin ?? null;
      const marketplace = entry.marketplace ?? null;
      const { id } = insert.get(entry.at, entry.action, entry.proto, entry.service, volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, entry.result, entry.error) as {
        id: number;
      };
      return { id, ...entry };
    },
    list(now) {
      purge.run(now - ACTIVITY_RETENTION_MS);
      const rows = select.all(MAX_ENTRIES) as unknown as (Omit<ActivityEntry, "volumes" | "pulsar" | "guest" | "protos" | "skills" | "source" | "mcp" | "plugin" | "marketplace"> & {
        volumes: string | null;
        pulsar: string | null;
        guest: string | null;
        protos: string | null;
        skills: string | null;
        source: string | null;
        mcp: string | null;
        plugin: string | null;
        marketplace: string | null;
      })[];
      // Each absent when the action has none, as ActionTarget has it.
      return rows.map(({ volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, ...entry }) => ({
        ...entry,
        ...(volumes === null ? {} : { volumes: JSON.parse(volumes) as string[] }),
        ...(pulsar === null ? {} : { pulsar }),
        ...(guest === null ? {} : { guest }),
        ...(protos === null ? {} : { protos: JSON.parse(protos) as string[] }),
        ...(skills === null ? {} : { skills: JSON.parse(skills) as string[] }),
        ...(source === null ? {} : { source }),
        ...(mcp === null ? {} : { mcp }),
        ...(plugin === null ? {} : { plugin }),
        ...(marketplace === null ? {} : { marketplace }),
      }));
    },
    close() {
      db.close();
    },
  };
}
