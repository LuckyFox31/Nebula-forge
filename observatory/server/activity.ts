import { DatabaseSync } from "node:sqlite";
import type { ActivityEntry, ActivityOrigin } from "../shared/activity.ts";

/** Actions older than this are purged: a useful trace, that does not grow without end (spec #42). */
export const ACTIVITY_RETENTION_MS = 90 * 24 * 60 * 60 * 1000;
/** The most entries the journal gives at once, newest first. */
const MAX_ENTRIES = 1000;

export interface ActivityStore {
  /** Writes an action in the journal, and purges those older than ACTIVITY_RETENTION_MS before it. */
  /** Its origin is the Observatory unless given: the CLI writes its own entries in the same journal. */
  record(entry: Omit<ActivityEntry, "id" | "origin"> & { origin?: ActivityOrigin }): ActivityEntry;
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
  // server of an action on one, the plugin or the marketplace of an action on one, who asked for it
  // (ActivityOrigin), the reason of a request for a Privileged Proto, the variable of the .env of an action on one,
  // never its value, and the Chart of an action on one, with its new name when renamed: the nebula CLI and the
  // warden write in this journal too, these columns only, once the Observatory created them. The bytes a clean of
// Docker freed (freed), a number kept as text like the rest, are written by the Observatory alone.
  const columns = db.prepare("SELECT name FROM pragma_table_info('activity')").all() as { name: string }[];
  for (const column of ["volumes", "pulsar", "guest", "protos", "skills", "source", "mcp", "plugin", "marketplace", "origin", "reason", "variable", "chart", "renamed", "freed"]) {
    if (!columns.some((existing) => existing.name === column)) db.exec(`ALTER TABLE activity ADD COLUMN ${column} TEXT`);
  }

  const insert = db.prepare(
    "INSERT INTO activity (at, action, proto, service, volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, origin, reason, variable, chart, renamed, result, error, freed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
  );
  const purge = db.prepare("DELETE FROM activity WHERE at < ?");
  const select = db.prepare(
    "SELECT id, at, action, proto, service, volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, origin, reason, variable, chart, renamed, result, error, freed FROM activity ORDER BY at DESC, id DESC LIMIT ?",
  );

  return {
    record({ origin = "observatory", ...entry }) {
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
      const reason = entry.reason ?? null;
      const variable = entry.variable ?? null;
      const chart = entry.chart ?? null;
      const renamed = entry.renamed ?? null;
      const freed = entry.freed ?? null;
      const { id } = insert.get(entry.at, entry.action, entry.proto, entry.service, volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, origin, reason, variable, chart, renamed, entry.result, entry.error, freed) as {
        id: number;
      };
      return { id, ...entry, origin };
    },
    list(now) {
      purge.run(now - ACTIVITY_RETENTION_MS);
      const rows = select.all(MAX_ENTRIES) as unknown as (Omit<ActivityEntry, "volumes" | "pulsar" | "guest" | "protos" | "skills" | "source" | "mcp" | "plugin" | "marketplace" | "origin" | "reason" | "variable" | "chart" | "renamed" | "freed"> & {
        origin: ActivityOrigin | null;
        reason: string | null;
        variable: string | null;
        chart: string | null;
        renamed: string | null;
        freed: string | number | null;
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
      return rows.map(({ volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, origin, reason, variable, chart, renamed, freed, ...entry }) => ({
        ...entry,
        origin: origin ?? "observatory",
        ...(volumes === null ? {} : { volumes: JSON.parse(volumes) as string[] }),
        ...(pulsar === null ? {} : { pulsar }),
        ...(guest === null ? {} : { guest }),
        ...(protos === null ? {} : { protos: JSON.parse(protos) as string[] }),
        ...(skills === null ? {} : { skills: JSON.parse(skills) as string[] }),
        ...(source === null ? {} : { source }),
        ...(mcp === null ? {} : { mcp }),
        ...(plugin === null ? {} : { plugin }),
        ...(marketplace === null ? {} : { marketplace }),
        ...(reason === null ? {} : { reason }),
        ...(variable === null ? {} : { variable }),
        ...(chart === null ? {} : { chart }),
        ...(renamed === null ? {} : { renamed }),
        ...(freed === null ? {} : { freed: Number(freed) }),
      }));
    },
    close() {
      db.close();
    },
  };
}
