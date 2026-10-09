import type { CliNursery, CliProto, ProtosState } from "../shared/protos.ts";
import { NebulaError, runNebula } from "./nebula.ts";
import type { ConfigChanges } from "./store.ts";

/**
 * Reads the state of every Proto and of the Nursery from nebula proto list --json, with the links of
 * the interface, and whether each session must restart to read the last changes of the configuration
 * of Claude: the global ones for every session, those of a Proto for its own.
 */
export async function readProtos(cli: string, codeServerUrl: string, changes: () => ConfigChanges): Promise<ProtosState> {
  const output = await runNebula(cli, ["proto", "list", "--json"]);
  let state: { protos: CliProto[]; nursery?: CliNursery };
  try {
    state = JSON.parse(output) as typeof state;
  } catch {
    throw new NebulaError("nebula proto list --json did not print JSON: is the nebula CLI up to date?");
  }
  const { global, protos } = changes();
  const nursery = state.nursery ?? { session: "unknown" };
  return {
    protos: state.protos.map((proto) => ({
      ...proto,
      privileged: proto.privileged ?? false,
      privileged_request: proto.privileged_request ?? null,
      memory: proto.memory ?? null,
      codeServerUrl: codeServerLink(codeServerUrl, proto.name, proto.path),
      code_server: proto.code_server ?? "stopped",
      restartNeeded: restartNeeded(proto, Math.max(global ?? 0, protos[proto.name] ?? 0)),
    })),
    nursery: { ...nursery, restartNeeded: restartNeeded(nursery, global ?? 0) },
  };
}

/**
 * Whether an active session started before the change (0 for none): a session whose start is unknown
 * is never flagged, rather than flagged for ever.
 */
function restartNeeded(session: Pick<CliNursery, "session" | "session_started">, changedAt: number): boolean {
  if (session.session !== "active" || !session.session_started || changedAt === 0) return false;
  const started = Date.parse(session.session_started);
  return !Number.isNaN(started) && started < changedAt;
}

/** The code-server of a Proto, under the prefix of its name (ADR 0031), opened on its folder: its folder parameter. */
export function codeServerLink(codeServerUrl: string, proto: string, folder: string): string {
  const url = new URL(`${encodeURIComponent(proto)}/`, codeServerUrl.endsWith("/") ? codeServerUrl : `${codeServerUrl}/`);
  url.searchParams.set("folder", folder);
  return url.toString();
}

export type FeedMessage = { event: "protos"; data: ProtosState } | { event: "failure"; data: { error: string } };

export interface Feed {
  /** Calls the listener with the current state at once, then at each change, until unsubscribed. */
  subscribe(listener: (message: FeedMessage) => void): () => void;
}

/**
 * The state of the Protos for every Device that listens: read every intervalMs while one listens,
 * by a single reader whoever the listeners, and sent only when it changed.
 */
export function createProtoFeed(read: () => Promise<ProtosState>, intervalMs: number): Feed {
  const listeners = new Set<(message: FeedMessage) => void>();
  let last: { message: FeedMessage; text: string } | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let reading = false;

  async function poll() {
    timer = null;
    reading = true;
    let message: FeedMessage;
    try {
      message = { event: "protos", data: await read() };
    } catch (error) {
      message = { event: "failure", data: { error: error instanceof NebulaError ? error.message : String(error) } };
    }
    reading = false;
    if (listeners.size === 0) {
      last = null;
      return;
    }
    const text = JSON.stringify(message);
    if (text !== last?.text) {
      last = { message, text };
      for (const listener of listeners) listener(message);
    }
    timer = setTimeout(poll, intervalMs);
  }

  return {
    subscribe(listener) {
      listeners.add(listener);
      if (last) listener(last.message);
      // The first listener starts the reads; the others join them.
      if (timer === null && !reading) void poll();
      return () => {
        listeners.delete(listener);
        if (listeners.size === 0) {
          if (timer !== null) clearTimeout(timer);
          timer = null;
          last = null;
        }
      };
    },
  };
}
