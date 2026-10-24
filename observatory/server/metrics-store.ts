import { DatabaseSync } from "node:sqlite";
import {
  firstSlot,
  HISTORY_RANGES,
  HISTORY_STEPS,
  type History,
  type HistoryRange,
  type HistoryStep,
  type ProtoPoint,
  type Sample,
  type ServerPoint,
} from "../shared/metrics.ts";

/** Samples older than this are purged: the history is light, and not data to protect (spec #42). */
export const RETENTION_MS = HISTORY_RANGES["7d"];
/** The most points a range of the history gives, whatever its length. */
const MAX_POINTS = 360;
const MINUTE = 60 * 1000;

export interface MetricsStore {
  /** Stores a sample, and purges those older than RETENTION_MS before it. */
  record(sample: Sample): void;
  /** The last sample stored, if any: what the live stream sends at once after a restart. */
  latest(): Sample | null;
  /**
   * The history of a range up to now, averaged over buckets of whole minutes, with the maximum of each
   * bucket; by steps (one bucket per step, aligned on the clock) when a step is given.
   */
  history(range: HistoryRange, now: number, step?: HistoryStep | null): History;
  close(): void;
}

/** The database of the metrics: its own file, next to that of the sessions, never backed up. */
export function openMetricsStore(path: string): MetricsStore {
  const db = new DatabaseSync(path);
  db.exec(`
    PRAGMA journal_mode = WAL;
    CREATE TABLE IF NOT EXISTS server_samples (
      at INTEGER PRIMARY KEY,
      cpu REAL NOT NULL,
      memory_used INTEGER NOT NULL,
      memory_total INTEGER NOT NULL,
      disk_used INTEGER NOT NULL,
      disk_total INTEGER NOT NULL,
      network_received REAL NOT NULL,
      network_sent REAL NOT NULL,
      uptime REAL
    );
    CREATE TABLE IF NOT EXISTS proto_samples (
      at INTEGER NOT NULL,
      proto TEXT NOT NULL,
      cpu REAL NOT NULL,
      memory INTEGER NOT NULL,
      PRIMARY KEY (at, proto)
    ) WITHOUT ROWID;
  `);
  // A database of before the uptime (#201) gains its column: its samples keep a null uptime.
  const columns = db.prepare("PRAGMA table_info(server_samples)").all() as unknown as { name: string }[];
  if (!columns.some((column) => column.name === "uptime")) db.exec("ALTER TABLE server_samples ADD COLUMN uptime REAL");

  const insertServer = db.prepare(`
    INSERT OR REPLACE INTO server_samples
      (at, cpu, memory_used, memory_total, disk_used, disk_total, network_received, network_sent, uptime)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
  `);
  const insertProto = db.prepare("INSERT OR REPLACE INTO proto_samples (at, proto, cpu, memory) VALUES (?, ?, ?, ?)");
  const purgeServer = db.prepare("DELETE FROM server_samples WHERE at < ?");
  const purgeProtos = db.prepare("DELETE FROM proto_samples WHERE at < ?");
  const selectLatest = db.prepare("SELECT * FROM server_samples ORDER BY at DESC LIMIT 1");
  const selectProtosAt = db.prepare("SELECT proto, cpu, memory FROM proto_samples WHERE at = ? ORDER BY proto");
  // Each sample falls in the bucket of its time rounded down. % works on integers, whereas the
  // parameters come as REAL from JavaScript: a division would not round.
  // Each bucket keeps the average of its samples and their maximum: a brief peak shows in the maximum
  // even when the average stays low. The buckets of a step start at :since, itself a whole step, so
  // that at - at % :bucket keeps them whole.
  const selectServer = db.prepare(`
    SELECT at - at % :bucket AS at, AVG(cpu) AS cpu, AVG(memory_used) AS memory_used,
      MAX(memory_total) AS memory_total, AVG(disk_used) AS disk_used, MAX(disk_total) AS disk_total,
      AVG(network_received) AS network_received, AVG(network_sent) AS network_sent,
      MAX(cpu) AS cpu_max, MAX(memory_used) AS memory_used_max, MAX(disk_used) AS disk_used_max,
      MAX(network_received) AS network_received_max, MAX(network_sent) AS network_sent_max,
      MAX(network_received + network_sent) AS network_max
    FROM server_samples WHERE at >= :since GROUP BY 1 ORDER BY 1
  `);
  const selectProtos = db.prepare(`
    SELECT at - at % :bucket AS at, proto, AVG(cpu) AS cpu, AVG(memory) AS memory,
      MAX(cpu) AS cpu_max, MAX(memory) AS memory_max
    FROM proto_samples WHERE at >= :since GROUP BY 2, 1 ORDER BY 2, 1
  `);

  return {
    record({ at, server, protos, uptime }) {
      db.exec("BEGIN");
      try {
        insertServer.run(
          at,
          server.cpu,
          server.memoryUsed,
          server.memoryTotal,
          server.diskUsed,
          server.diskTotal,
          server.networkReceived,
          server.networkSent,
          uptime,
        );
        for (const proto of protos) insertProto.run(at, proto.name, proto.cpu, proto.memory);
        purgeServer.run(at - RETENTION_MS);
        purgeProtos.run(at - RETENTION_MS);
        db.exec("COMMIT");
      } catch (error) {
        db.exec("ROLLBACK");
        throw error;
      }
    },
    latest() {
      const row = selectLatest.get() as ServerRow | undefined;
      if (!row) return null;
      const protos = (selectProtosAt.all(row.at) as unknown as ProtoRow[]).map((proto) => ({
        name: proto.proto,
        cpu: proto.cpu,
        memory: proto.memory,
      }));
      return { at: row.at, server: serverPoint(row), protos, error: null, uptime: row.uptime ?? null };
    },
    history(range, now, step = null) {
      const length = HISTORY_RANGES[range];
      const bucketMs = step ? HISTORY_STEPS[step] : Math.ceil(length / MAX_POINTS / MINUTE) * MINUTE;
      const from = step ? firstSlot(range, step, now) : now - length;
      const params = { bucket: bucketMs, since: from };
      const server = (selectServer.all(params) as unknown as ServerRow[]).map((row) => ({
        at: row.at,
        ...serverPoint(row),
        max: {
          cpu: row.cpu_max ?? row.cpu,
          memoryUsed: row.memory_used_max ?? row.memory_used,
          diskUsed: row.disk_used_max ?? row.disk_used,
          networkReceived: row.network_received_max ?? row.network_received,
          networkSent: row.network_sent_max ?? row.network_sent,
          network: row.network_max ?? row.network_received + row.network_sent,
        },
      }));
      const protos: Record<string, ProtoPoint[]> = {};
      for (const row of selectProtos.all(params) as unknown as ProtoRow[]) {
        (protos[row.proto] ??= []).push({
          at: row.at,
          cpu: row.cpu,
          memory: Math.round(row.memory),
          max: { cpu: row.cpu_max ?? row.cpu, memory: row.memory_max ?? row.memory },
        });
      }
      return { range, step, bucketMs, from, server, protos };
    },
    close() {
      db.close();
    },
  };
}

interface ServerRow {
  at: number;
  cpu: number;
  memory_used: number;
  memory_total: number;
  disk_used: number;
  disk_total: number;
  network_received: number;
  network_sent: number;
  /** Only in the row of the last sample: the history leaves it out. */
  uptime?: number | null;
  /** Only in the rows of the history: the maximum of each value over its bucket. */
  cpu_max?: number;
  memory_used_max?: number;
  disk_used_max?: number;
  network_received_max?: number;
  network_sent_max?: number;
  network_max?: number;
}

interface ProtoRow {
  at: number;
  proto: string;
  cpu: number;
  memory: number;
  /** Only in the rows of the history: the maximum of each value over its bucket. */
  cpu_max?: number;
  memory_max?: number;
}

function serverPoint(row: ServerRow): Omit<ServerPoint, "at" | "max"> {
  return {
    cpu: row.cpu,
    memoryUsed: Math.round(row.memory_used),
    memoryTotal: row.memory_total,
    diskUsed: Math.round(row.disk_used),
    diskTotal: row.disk_total,
    networkReceived: row.network_received,
    networkSent: row.network_sent,
  };
}
