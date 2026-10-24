import { isActive, type Guest } from "../../shared/guests.ts";
import type { Volume } from "../../shared/docker.ts";
import type { Proto, ProtoService } from "../../shared/protos.ts";
import type { CliPulsar } from "../../shared/pulsars.ts";

// The tabs of the page of a Proto (spec #195, mockup Proto), in their order, with the routes each one
// holds and the count beside its name, and the facts of its header: pure, without Vue, tested in
// test/proto-tabs.test.ts. The page (pages/ProtoPage.vue) and the command palette draw them; each tab
// of the page fills its own panel.
//
// Overview and Configurations carry no count, as in the mockup; every other tab counts what it lists:
// the services of the compose file, the Previews, the Pulsars, the volumes of its project, the Guests
// whose access still runs, the variables of its .env, the Charts. A count still unknown (its list not
// read yet, or unreadable) is null, and nothing shows.

/** The tabs of a Proto, in the order of the page. */
export const PROTO_TABS = [
  { id: "overview", route: "proto", routes: ["proto"] },
  { id: "services", route: "proto-services", routes: ["proto-services", "logs"] },
  { id: "previews", route: "proto-previews", routes: ["proto-previews"] },
  { id: "pulsars", route: "proto-pulsars", routes: ["proto-pulsars", "pulsar"] },
  { id: "volumes", route: "proto-volumes", routes: ["proto-volumes"] },
  { id: "sharing", route: "proto-sharing", routes: ["proto-sharing"] },
  { id: "variables", route: "proto-variables", routes: ["proto-variables"] },
  { id: "charts", route: "proto-charts", routes: ["proto-charts"] },
  {
    id: "configurations",
    route: "proto-configurations",
    routes: ["proto-configurations", "proto-configurations-skills", "proto-configurations-claude", "proto-configurations-mcp"],
  },
] as const;

export type ProtoTabId = (typeof PROTO_TABS)[number]["id"];

/** The tab a route of the page of a Proto is in (the logs of a service in Services, a Pulsar in Pulsars); null for another route. */
export function tabOf(routeName: string | null | undefined): ProtoTabId | null {
  return PROTO_TABS.find((tab) => (tab.routes as readonly string[]).includes(String(routeName)))?.id ?? null;
}

/** What the counts are read from: each list as known, null while it is not. */
export interface ProtoTabSources {
  proto: Pick<Proto, "name" | "services" | "previews" | "error">;
  /** The Pulsars of every Proto. */
  pulsars: Pick<CliPulsar, "proto">[] | null;
  /** The Guests, every one of them. */
  guests: Guest[] | null;
  /** The variables of its .env. */
  variables: number | null;
  /** The volumes of every compose project. */
  volumes: Pick<Volume, "proto">[] | null;
  /** Its Charts. */
  charts: number | null;
  /** Now, in milliseconds: an access that ended no longer counts. */
  now: number;
}

/** The count beside each tab; null for none (Overview, Configurations) or one still unknown. */
export function protoTabCounts(sources: ProtoTabSources): Record<ProtoTabId, number | null> {
  const { proto } = sources;
  return {
    overview: null,
    services: proto.error ? null : proto.services.length,
    previews: proto.previews.length,
    pulsars: sources.pulsars?.filter((pulsar) => pulsar.proto === proto.name).length ?? null,
    volumes: sources.volumes?.filter((volume) => volume.proto === proto.name).length ?? null,
    sharing: sources.guests ? sharingGuests(sources.guests, proto.name, sources.now).length : null,
    variables: sources.variables,
    charts: sources.charts,
    configurations: null,
  };
}

/** The Guests that open the Previews of a Proto now: listed on it, their access still running. */
export function sharingGuests(guests: Guest[], proto: string, now: number): Guest[] {
  return guests.filter((guest) => guest.protos.includes(proto) && isActive(guest, now));
}

/** A service runs: its container is up. */
export const isRunning = (service: ProtoService) => service.state === "running";

/** The services of a Proto that run, against all of them: "4 / 4 services". */
export function runningServices(proto: Pick<Proto, "services">): { running: number; total: number } {
  return { running: proto.services.filter(isRunning).length, total: proto.services.length };
}

/**
 * The tone of the dot of a service: ok while it runs healthy (or without a healthcheck), warn while it
 * starts, restarts or runs unhealthy, bad once it exited or died while its Proto runs (nobody asked),
 * faint without a container or in a stopped Proto, where an exited service is what was asked.
 */
export function serviceTone(service: ProtoService, status: Proto["status"]): "ok" | "warn" | "bad" | "faint" {
  if (service.state === "running") return service.health === "unhealthy" || service.health === "starting" ? "warn" : "ok";
  if (service.state === "restarting" || service.state === "paused") return "warn";
  if ((service.state === "exited" || service.state === "dead") && status !== "stopped") return "bad";
  return "faint";
}
