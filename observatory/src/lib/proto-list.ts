// What the list of the Protos (spec #195, ticket #203) tells of each Proto: its state, whether it needs the owner's
// attention, which filter of the list shows it and how many each filter holds, and the line of its session. Read from
// what nebula proto list --json says alone, Vue-free, to be tested alone (test/proto-list.test.ts); the page only draws it.

import { memoryAlert, type Proto, type ProtoService } from "../../shared/protos.ts";

/** The filters of the list, in the order of their segments: every Proto, those that run (in part too), those that need the owner, the stopped ones. */
export const PROTO_FILTERS = ["all", "running", "attention", "stopped"] as const;
export type ProtoFilter = (typeof PROTO_FILTERS)[number];

/** The state a row shows: the status of its compose, or unreadable when Docker Compose cannot read its compose file. */
export type ProtoListState = "running" | "partial" | "stopped" | "unreadable";

/** The fields of a Proto the list reads. */
export type ListedProto = Pick<Proto, "name" | "status" | "services" | "error" | "privileged_request" | "memory">;

/** The state of a Proto in the list. */
export function protoState(proto: Pick<Proto, "status" | "error">): ProtoListState {
  return proto.error ? "unreadable" : proto.status;
}

/**
 * The services of a Proto that stopped without being asked, or are unhealthy, while it runs: what turns its row to
 * attention. Nothing for a stopped Proto, whose services are meant to be stopped.
 */
export function brokenServices(proto: Pick<Proto, "status" | "services">): ProtoService[] {
  if (proto.status === "stopped") return [];
  return proto.services.filter((service) => ["exited", "dead", "restarting"].includes(service.state) || service.health === "unhealthy");
}

/**
 * Whether a Proto waits for the owner: Docker cannot read it, it runs in part or a service broke, a request to make it a
 * Privileged Proto waits, or it is near its ceiling of memory or a process of it was killed by it (the facts the Inbox
 * lists, lib/sky.ts, plus what a row shows as broken).
 */
export function needsAttention(proto: ListedProto): boolean {
  return (
    !!proto.error ||
    proto.status === "partial" ||
    brokenServices(proto).length > 0 ||
    !!proto.privileged_request ||
    memoryAlert(proto.memory) !== null
  );
}

/** Whether a filter shows a Proto. Running counts the Protos that run in part, as the headline does. */
export function inProtoFilter(proto: ListedProto, filter: ProtoFilter): boolean {
  switch (filter) {
    case "running":
      return proto.status !== "stopped";
    case "attention":
      return needsAttention(proto);
    case "stopped":
      return proto.status === "stopped";
    default:
      return true;
  }
}

/** How many Protos each filter shows, whatever is typed in the search field. */
export function protoFilterCounts(protos: ListedProto[]): Record<ProtoFilter, number> {
  const counts = { all: 0, running: 0, attention: 0, stopped: 0 };
  for (const proto of protos) for (const filter of PROTO_FILTERS) if (inProtoFilter(proto, filter)) counts[filter]++;
  return counts;
}

/** The Protos a filter shows whose name holds what is typed (case ignored, spaces around ignored), in the order given. */
export function listedProtos<T extends ListedProto>(protos: T[], filter: ProtoFilter, query: string): T[] {
  const needle = query.trim().toLowerCase();
  return protos.filter((proto) => (!needle || proto.name.toLowerCase().includes(needle)) && inProtoFilter(proto, filter));
}

/** How a row tells its Claude session: live when active, else the state systemd gives (stopped, failed, starting...). */
export function sessionTone(session: string): "ok" | "bad" | "mute" {
  if (session === "active") return "ok";
  if (session === "failed") return "bad";
  return "mute";
}
