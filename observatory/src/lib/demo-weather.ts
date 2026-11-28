import { hasLostAccess } from "../../shared/guests.ts";
import type { Sample } from "../../shared/metrics.ts";
import type { Proto } from "../../shared/protos.ts";
import type { PulsarsOverview, PulseSummary } from "../../shared/pulsars.ts";
import { HEAVY_AT, STORM_AT, SIGNAL_LOST_MS, type SkySnapshot, type SkyState } from "./sky.ts";

// The weather of the demo mode (spec #195: "un moyen de passer d'un état à l'autre"): the snapshot of
// the demo, changed so that the sky reads the state asked for. Only the switch of the demo mode
// (components/overview/DemoWeather.vue, loaded under the development server alone) imports it: never
// part of the build served by Nebula. Pure: the same snapshot and state always give the same snapshot.
//
// To reach a state, the causes of every more serious state are taken away (a fresh sample, the metrics
// below 85 %, the Protos healed), then its own cause is added; the causes of the less serious states
// may stay, as they would on a real Nebula. Protos, Pulsars and Guests change in the snapshot only:
// the overview draws its lists from the same snapshot, so its page agrees with its headline.

const MINUTE = 60_000;
/** Below HEAVY_AT: the share a metric is brought down to. */
const QUIET = 0.6;

/** A fresh sample, Docker answering, every metric of the server below HEAVY_AT. */
function quietSample(sample: Sample, now: number): Sample {
  const { server } = sample;
  return {
    ...sample,
    at: now - 20_000,
    error: null,
    server: {
      ...server,
      cpu: Math.min(server.cpu, QUIET),
      memoryUsed: Math.min(server.memoryUsed, server.memoryTotal * QUIET),
      diskUsed: Math.min(server.diskUsed, server.diskTotal * QUIET),
    },
  };
}

/** A Proto that runs as it should: every service up and healthy, nothing killed, well below its ceiling. */
function healed(proto: Proto): Proto {
  if (proto.status === "stopped") return { ...proto, memory: proto.memory && { ...proto.memory, oom_kills: 0 } };
  const memory = proto.memory && {
    ...proto.memory,
    oom_kills: 0,
    used: proto.memory.used !== null && proto.memory.limit ? Math.min(proto.memory.used, proto.memory.limit * 0.5) : proto.memory.used,
  };
  return {
    ...proto,
    status: "running",
    services: proto.services.map((service) => ({ ...service, state: "running", health: service.health && "healthy" })),
    memory,
  };
}

/** A Proto stopped: every service with it, nothing used. */
function asleep(proto: Proto): Proto {
  return {
    ...proto,
    status: "stopped",
    session: "inactive",
    services: proto.services.map((service) => ({ ...service, state: "exited", health: null })),
    memory: proto.memory && { ...proto.memory, used: null, oom_kills: 0 },
  };
}

/** The Pulsars, none failing: each recent Pulse passed. */
function passing(pulsars: PulsarsOverview | null): PulsarsOverview | null {
  if (!pulsars) return pulsars;
  const passed = (pulse: PulseSummary): PulseSummary => (pulse.status === "skipped" ? pulse : { ...pulse, status: "success", exit_code: 0 });
  return {
    paused: false,
    pulsars: pulsars.pulsars.map((pulsar) => ({ ...pulsar, recent: pulsar.recent.map(passed), lastPulse: pulsar.lastPulse && passed(pulsar.lastPulse) })),
  };
}

/** Every Pulsar paused for three hours: the Pulses due meanwhile skipped, one an hour. */
function paused(pulsars: PulsarsOverview | null, now: number): PulsarsOverview {
  const list = passing(pulsars)?.pulsars ?? [];
  return {
    paused: true,
    pulsars: list.map((pulsar) => {
      const skipped = [1, 2, 3].map(
        (hours): PulseSummary => ({
          id: `${pulsar.proto}.${pulsar.name}.demo-${hours}`,
          proto: pulsar.proto,
          pulsar: pulsar.name,
          kind: pulsar.kind,
          status: "skipped",
          reason: "all Pulsars paused",
          started: new Date(now - hours * 60 * MINUTE + 5 * MINUTE).toISOString(),
          duration: 0,
          exit_code: null,
          turns: null,
          pull_request: null,
          clone: null,
        }),
      );
      return { ...pulsar, next: null, recent: [...skipped, ...pulsar.recent], lastPulse: skipped[0]! };
    }),
  };
}

/** The snapshot of the demo, changed so that its headline is the state given. */
export function demoWeather(snapshot: SkySnapshot, state: SkyState): SkySnapshot {
  const { now } = snapshot;
  const sample = snapshot.sample && quietSample(snapshot.sample, now);
  const protos = snapshot.protos ?? [];
  const calmProtos = protos.map(healed).map((proto) => ({ ...proto, privileged_request: null, github_access: null }));
  const guests = (snapshot.guests ?? []).filter((guest) => !hasLostAccess(guest, now));
  // Nothing in the Inbox, nothing broken, nothing full: the calm of a clear sky.
  const clear: SkySnapshot = {
    ...snapshot,
    sample,
    protos: calmProtos,
    pulsars: passing(snapshot.pulsars),
    guests,
    // Not read: neither a connection out of reach, nor the organization of the Protos to connect (ADR 0038).
    connections: null,
    disconnected: [],
    available: null,
    base: null,
  };
  const withSample = (change: (sample: Sample) => Sample): SkySnapshot => ({ ...snapshot, sample: sample && change(sample) });

  switch (state) {
    case "signal-lost":
      // The last sample long ago, or, before any, the samples listened to long ago without one.
      return {
        ...snapshot,
        sample: snapshot.sample && { ...snapshot.sample, at: now - SIGNAL_LOST_MS - 8 * MINUTE },
        listening: now - SIGNAL_LOST_MS - 8 * MINUTE,
      };
    case "storm":
      return withSample((fresh) => ({ ...fresh, server: { ...fresh.server, diskUsed: Math.round(fresh.server.diskTotal * (STORM_AT + 0.01)) } }));
    case "turbulence": {
      // The first Proto with services that runs loses its last one, as if it had crashed.
      const index = protos.findIndex((proto) => proto.status !== "stopped" && proto.services.length > 0);
      const target = index >= 0 ? index : 0;
      const broken = protos.map((proto, at) => {
        if (at !== target) return proto;
        const services = proto.services.length > 0 ? proto.services : [{ name: "web", state: "running", health: null }];
        return {
          ...proto,
          status: services.length > 1 ? ("partial" as const) : ("running" as const),
          services: services.map((service, place) => (place === services.length - 1 ? { ...service, state: "exited" } : service)),
        };
      });
      return { ...snapshot, sample, protos: broken };
    }
    case "heavy":
      return {
        ...snapshot,
        sample: sample && { ...sample, server: { ...sample.server, memoryUsed: Math.round(sample.server.memoryTotal * (HEAVY_AT + 0.06)) } },
        protos: protos.map(healed),
      };
    case "calm": {
      const original = snapshot.guests ?? [];
      // What waits on the owner stays (a request, a failing Pulsar, a lost Guest); something waits at least.
      const waiting = protos.map(healed).map((proto, index) => ({
        ...proto,
        privileged_request:
          protos[index]!.privileged_request ??
          (index === 0 ? { reason: "its renderer needs the network of the server", origin: "session" as const, at: new Date(now - 12 * MINUTE).toISOString() } : null),
      }));
      return { ...snapshot, sample, protos: waiting, guests: original };
    }
    case "on-hold":
      return { ...clear, pulsars: paused(snapshot.pulsars, now) };
    case "dawn":
      return { ...clear, protos: [], pulsars: { paused: false, pulsars: [] }, guests: guests.map((guest) => ({ ...guest, protos: [] })) };
    case "night":
      return { ...clear, protos: calmProtos.map(asleep) };
    case "clear": {
      // At least one Proto runs.
      const running = calmProtos.some((proto) => proto.status !== "stopped");
      return running ? clear : { ...clear, protos: calmProtos.map((proto, index) => (index === 0 ? healed({ ...proto, status: "running" }) : proto)) };
    }
  }
}
