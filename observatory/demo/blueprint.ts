import { createHash } from "node:crypto";
import type { Blueprint, ProtoBlueprint } from "../shared/blueprint.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The Blueprints of the Protos of the demo (ADR 0033), as nebula proto blueprint shows and exports them: each one valid,
// written by the export from the state of its Proto, never with a value.

/** The Blueprint of each Proto that has one. */
export type DemoBlueprints = Record<string, Blueprint>;

/** The Blueprints the demo starts with: shop has one, written by hand with a generated variable and a default. */
export function seedBlueprints(): DemoBlueprints {
  return {
    shop: {
      version: 1,
      env: [
        { name: "DATABASE_URL", description: "The address of the database of the compose file.", mode: "default", default: "postgres://shop@db:5432/shop" },
        { name: "STRIPE_SECRET_KEY", description: "A key of the test mode of Stripe.", mode: "provide", default: null },
        { name: "SESSION_SECRET", description: null, mode: "generate", default: null },
      ],
      mcp_tokens: [],
      previews: [{ service: "web", port: 3000, subdomain: "shop" }],
      pulsars: [],
      memory_max: null,
      privileged: null,
    },
  };
}

function pathOf(proto: string): string {
  return `/home/dev/protos/${proto}/nebula.blueprint.yml`;
}

function digest(blueprint: Blueprint | undefined): string {
  return blueprint === undefined ? "none" : createHash("sha256").update(JSON.stringify(blueprint)).digest("hex");
}

/** The Blueprint of a Proto, as nebula proto blueprint show --json prints it. */
export function showBlueprint(state: DemoState, proto: string): ProtoBlueprint {
  const blueprint = (state.blueprints ?? {})[proto];
  return {
    proto,
    path: pathOf(proto),
    sha256: digest(blueprint),
    check: blueprint === undefined ? null : { valid: true, version: blueprint.version, newer: false, errors: [], ignored: [], blueprint },
  };
}

/** A size of memory in bytes as nebula proto limit --memory takes it, in the largest unit that holds it whole. */
function memoryText(size: number): string {
  for (const [unit, factor] of [["T", 2 ** 40], ["G", 2 ** 30], ["M", 2 ** 20], ["K", 2 ** 10]] as const) {
    if (size % factor === 0) return `${size / factor}${unit}`;
  }
  return String(size);
}

/**
 * Writes the Blueprint of a Proto from its state, as nebula proto blueprint export does: its Previews, its Pulsars, the
 * names of its variables (each to provide) and MCP tokens, its own ceiling of memory. Status 3 when the Blueprint
 * changed since it was read.
 */
export function exportBlueprint(state: DemoState, name: string, expected: string): string {
  const proto = state.protos.find((candidate) => candidate.name === name);
  if (!proto) throw new DemoError(`no Proto named '${name}' in /home/dev/protos: see nebula proto list`);
  state.blueprints ??= {};
  if (digest(state.blueprints[name]) !== expected) {
    throw new DemoError(`${pathOf(name)} changed since it was read, by the session of ${name} maybe: read it again`, 3);
  }
  const blueprint: Blueprint = {
    version: 1,
    env: (state.env[name]?.variables ?? []).map(([variable]) => ({ name: variable, description: null, mode: "provide", default: null })),
    mcp_tokens: Object.keys(state.tokens[name] ?? {}).sort().map((token) => ({ name: token, description: null })),
    previews: proto.previews
      .flatMap((preview) => (preview.service === null ? [] : [{ service: preview.service, port: preview.port, subdomain: new URL(preview.url).hostname.split(".")[0]! }]))
      .sort((a, b) => a.service.localeCompare(b.service)),
    pulsars: state.pulsars
      .filter((pulsar) => pulsar.proto === name)
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((pulsar) =>
        pulsar.kind === "shell"
          ? { name: pulsar.name, kind: "shell", schedule: pulsar.schedule, command: pulsar.command ?? "" }
          : { name: pulsar.name, kind: "claude", schedule: pulsar.schedule, prompt: pulsar.prompt ?? "" },
      ),
    memory_max: proto.memory?.custom && proto.memory.limit !== null ? memoryText(proto.memory.limit) : null,
    privileged: null,
  };
  state.blueprints[name] = blueprint;
  return (
    `Exported the Blueprint of ${name} to ${pathOf(name)}, not committed: ${blueprint.env.length} variables to provide, ` +
    `${blueprint.mcp_tokens.length} MCP tokens, ${blueprint.previews.length} Previews, ${blueprint.pulsars.length} Pulsars\n`
  );
}

/** After the deletion of a Proto: its Blueprint goes with its folder. */
export function forgetProtoBlueprint(state: DemoState, proto: string) {
  if (state.blueprints) delete state.blueprints[proto];
}
