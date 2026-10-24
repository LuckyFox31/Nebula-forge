// Shared by the server and the interface: the metrics of the server and of each Proto, sampled once
// a minute (server/metrics.ts), as the API serves them live and as history.

/** The server at one time. cpu is a share of all its cores, from 0 to 1; sizes are in bytes. */
export interface ServerMetrics {
  cpu: number;
  memoryUsed: number;
  memoryTotal: number;
  diskUsed: number;
  diskTotal: number;
  /** Bytes per second over the last minute, on the network interfaces of the server. */
  networkReceived: number;
  networkSent: number;
}

/** A Proto at one time: the sum of its running containers. cpu is a share of the whole server. */
export interface ProtoMetrics {
  name: string;
  cpu: number;
  memory: number;
}

/** One sample, as the live stream sends it. */
export interface Sample {
  /** Milliseconds since the epoch. */
  at: number;
  server: ServerMetrics;
  /** The Protos with a running container. */
  protos: ProtoMetrics[];
  /** Why Docker could not tell what the Protos use; null when it did. */
  error: string | null;
  /**
   * How long the server had been running at this time, in seconds, as the kernel counts it (/proc/uptime);
   * null when it could not be read, and for a sample stored before the Observatory knew it.
   */
  uptime: number | null;
}

/** How far back the history goes. */
export const HISTORY_RANGES = { "1h": 60 * 60 * 1000, "24h": 24 * 60 * 60 * 1000, "7d": 7 * 24 * 60 * 60 * 1000 } as const;
export type HistoryRange = keyof typeof HISTORY_RANGES;

export interface ServerPoint extends ServerMetrics {
  at: number;
}

export interface ProtoPoint {
  at: number;
  cpu: number;
  memory: number;
}

/** The history of a range, averaged over buckets of bucketMs: a few hundred points at most. */
export interface History {
  range: HistoryRange;
  bucketMs: number;
  server: ServerPoint[];
  /** The points of each Proto, by name. */
  protos: Record<string, ProtoPoint[]>;
}
