import type { CliProto, Nursery, ProtosState } from "../shared/protos.ts";
import { NebulaError, runNebula } from "./nebula.ts";

/**
 * Reads the state of every Proto and of the Nursery from nebula proto list --json, with the links of
 * the interface.
 */
export async function readProtos(cli: string, codeServerUrl: string): Promise<ProtosState> {
  const output = await runNebula(cli, ["proto", "list", "--json"]);
  let state: { protos: CliProto[]; nursery?: Nursery };
  try {
    state = JSON.parse(output) as typeof state;
  } catch {
    throw new NebulaError("nebula proto list --json did not print JSON: is the nebula CLI up to date?");
  }
  return {
    protos: state.protos.map((proto) => ({ ...proto, codeServerUrl: codeServerLink(codeServerUrl, proto.path) })),
    nursery: state.nursery ?? { session: "unknown" },
  };
}

/** code-server opened on a folder: its folder parameter. */
function codeServerLink(codeServerUrl: string, folder: string): string {
  const url = new URL(codeServerUrl);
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
