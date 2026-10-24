import { DatabaseSync, type SQLInputValue } from "node:sqlite";
import {
  ACTIVITY_ACTIONS,
  ACTIVITY_ORIGINS,
  type ActivityAction,
  type ActivityCounts,
  type ActivityDays,
  type ActivityEntry,
  type ActivityFacets,
  type ActivityFilters,
  type ActivityOrder,
  type ActivityOrigin,
  type ActivityPage,
  NO_PROTO,
  NURSERY,
  REFUSAL_SQL,
} from "../shared/activity.ts";

/** Actions older than this are purged: a useful trace, that does not grow without end (spec #42). */
export const ACTIVITY_RETENTION_MS = 90 * 24 * 60 * 60 * 1000;
/** The most entries the journal gives at once without a page asked, newest first. */
const MAX_ENTRIES = 1000;

/** A page of the journal to read: its filters, its order, the cursor of the page before (none for the first), its size. */
export interface ActivityPageQuery extends ActivityFilters {
  order: ActivityOrder;
  after: ActivityCursor | null;
  limit: number;
}

/** Where a page of the journal ends: its last entry, by time then id, as the journal is ordered. */
export interface ActivityCursor {
  at: number;
  id: number;
}

/** The cursor of the page after the entry: "<at>.<id>", opaque to the interface. */
export function cursorOf(entry: Pick<ActivityEntry, "at" | "id">): string {
  return `${entry.at}.${entry.id}`;
}

/** The cursor read back from after; null when it is none. */
export function parseCursor(text: string): ActivityCursor | null {
  const match = /^(\d{1,15})\.(\d{1,15})$/.exec(text);
  return match ? { at: Number(match[1]), id: Number(match[2]) } : null;
}

export interface ActivityStore {
  /** Writes an action in the journal, and purges those older than ACTIVITY_RETENTION_MS before it. */
  /** Its origin is the Observatory unless given: the CLI writes its own entries in the same journal. */
  record(entry: Omit<ActivityEntry, "id" | "origin"> & { origin?: ActivityOrigin }): ActivityEntry;
  /** The actions of the last ACTIVITY_RETENTION_MS, newest first, at most MAX_ENTRIES; older ones are purged. */
  list(now: number): ActivityEntry[];
  /** A page of the journal, filtered, in the order asked, after the cursor of the page before (spec #195). */
  page(now: number, query: ActivityPageQuery): ActivityPage;
  /** The entries per day over the retention, in the time zone given, refusals counted apart. */
  days(now: number, timezone: string): ActivityDays;
  close(): void;
}

/** The columns of an entry. */
const COLUMNS =
  "id, at, action, proto, service, volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, origin, reason, variable, chart, renamed, result, error, freed";

/** An entry as the table holds it: its lists in JSON, each column an action has not null. */
type Row = Omit<ActivityEntry, "volumes" | "pulsar" | "guest" | "protos" | "skills" | "source" | "mcp" | "plugin" | "marketplace" | "origin" | "reason" | "variable" | "chart" | "renamed" | "freed"> & {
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
};

/** An entry as the interface reads it: each column absent when the action has none, as ActionTarget has it. */
function entryOf({ volumes, pulsar, guest, protos, skills, source, mcp, plugin, marketplace, origin, reason, variable, chart, renamed, freed, ...entry }: Row): ActivityEntry {
  return {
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
  };
}

/** The day of a moment, YYYY-MM-DD, in the time zone of the formatter. */
function dayOf(format: Intl.DateTimeFormat, at: number): string {
  const parts = Object.fromEntries(format.formatToParts(at).map((part) => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

/**
 * The SQL of the filters, with their parameters; the result left out for the counts, which tell each result. The Nursery
 * is its session (proto nursery) and the commands it asked for, on no Proto; NO_PROTO the other entries on no Proto.
 */
function filtersSql(filters: ActivityFilters, since: number, withResult: boolean): { where: string; params: SQLInputValue[] } {
  const clauses = ["at >= ?"];
  const params: SQLInputValue[] = [since];
  if (filters.proto === NO_PROTO) clauses.push("proto IS NULL AND COALESCE(origin, 'observatory') <> 'nursery'");
  else if (filters.proto === NURSERY) clauses.push("(proto = 'nursery' OR (proto IS NULL AND origin = 'nursery'))");
  else if (filters.proto !== undefined) {
    clauses.push("proto = ?");
    params.push(filters.proto);
  }
  if (filters.origin !== undefined) {
    clauses.push("COALESCE(origin, 'observatory') = ?");
    params.push(filters.origin);
  }
  if (filters.action !== undefined) {
    clauses.push("action = ?");
    params.push(filters.action);
  }
  if (withResult && filters.result === "refused") clauses.push(REFUSAL_SQL);
  else if (withResult && filters.result !== undefined) {
    clauses.push("result = ?");
    params.push(filters.result);
  }
  return { where: clauses.join(" AND "), params };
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
  const select = db.prepare(`SELECT ${COLUMNS} FROM activity ORDER BY at DESC, id DESC LIMIT ?`);
  const perDay = db.prepare(`SELECT at, ${REFUSAL_SQL} AS refused FROM activity WHERE at >= ?`);

  /** How many entries match the filters but the result, for each result. */
  function counts(filters: ActivityFilters, since: number): ActivityCounts {
    const { where, params } = filtersSql(filters, since, false);
    const row = db
      .prepare(
        `SELECT COUNT(*) AS everything, COALESCE(SUM(result = 'succeeded'), 0) AS succeeded, COALESCE(SUM(result = 'failed'), 0) AS failed, COALESCE(SUM(${REFUSAL_SQL}), 0) AS refused FROM activity WHERE ${where}`,
      )
      .get(...params) as { everything: number; succeeded: number; failed: number; refused: number };
    return { all: row.everything, succeeded: row.succeeded, failed: row.failed, refused: row.refused };
  }

  /** The Protos, actions and origins of the journal since then: what its filters offer. */
  function facets(since: number): ActivityFacets {
    const distinct = (expression: string) =>
      (db.prepare(`SELECT DISTINCT ${expression} AS value FROM activity WHERE at >= ?`).all(since) as { value: string | null }[]).map((row) => row.value);
    // The commands the Nursery asked for are on no Proto: they are the Nursery's all the same.
    const protos = distinct(`CASE WHEN proto IS NULL AND origin = 'nursery' THEN '${NURSERY}' ELSE proto END`);
    const actions = new Set(distinct("action"));
    const origins = new Set(distinct("COALESCE(origin, 'observatory')"));
    return {
      protos: [...protos.filter((proto): proto is string => proto !== null).sort(), ...(protos.includes(null) ? [NO_PROTO] : [])],
      actions: ACTIVITY_ACTIONS.filter((action: ActivityAction) => actions.has(action)),
      origins: ACTIVITY_ORIGINS.filter((origin: ActivityOrigin) => origins.has(origin)),
    };
  }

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
      return (select.all(MAX_ENTRIES) as unknown as Row[]).map(entryOf);
    },
    page(now, { order, after, limit, ...filters }) {
      purge.run(now - ACTIVITY_RETENTION_MS);
      const since = now - ACTIVITY_RETENTION_MS;
      const { where, params } = filtersSql(filters, since, true);
      // By time then id, both ways: the CLI and the warden write in the journal too, their ids not in the order of time.
      const direction = order === "oldest" ? "ASC" : "DESC";
      const beyond = order === "oldest" ? ">" : "<";
      const cursor = after === null ? "" : ` AND (at ${beyond} ? OR (at = ? AND id ${beyond} ?))`;
      const rows = db
        .prepare(`SELECT ${COLUMNS} FROM activity WHERE ${where}${cursor} ORDER BY at ${direction}, id ${direction} LIMIT ?`)
        .all(...params, ...(after === null ? [] : [after.at, after.at, after.id]), limit + 1) as unknown as Row[];
      const entries = rows.slice(0, limit).map(entryOf);
      const last = entries.at(-1);
      return { entries, next: rows.length > limit && last ? cursorOf(last) : null, counts: counts(filters, since), facets: facets(since) };
    },
    days(now, timezone) {
      purge.run(now - ACTIVITY_RETENTION_MS);
      const since = now - ACTIVITY_RETENTION_MS;
      const format = new Intl.DateTimeFormat("en-US", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" });
      const byDay = new Map<string, { count: number; refusals: number }>();
      for (const { at, refused } of perDay.all(since) as { at: number; refused: number }[]) {
        const day = dayOf(format, at);
        const seen = byDay.get(day) ?? { count: 0, refusals: 0 };
        seen.count += 1;
        seen.refusals += refused;
        byDay.set(day, seen);
      }
      return {
        today: dayOf(format, now),
        kept: dayOf(format, since),
        timezone,
        days: [...byDay].map(([day, seen]) => ({ day, ...seen })).sort((a, b) => a.day.localeCompare(b.day)),
      };
    },
    close() {
      db.close();
    },
  };
}
