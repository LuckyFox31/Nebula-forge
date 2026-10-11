import { createHash } from "node:crypto";
import {
  type Blueprint,
  type BlueprintEnvMode,
  BLUEPRINT_ENV_MODES,
  type ProtoBlueprint,
  type UnexportedPulsar,
  type UnexportedPulsarSetting,
} from "../shared/blueprint.ts";
import { ENV_NAME, isEnvValue } from "../shared/env.ts";
import { DEFAULT_MAX_TURNS, DEFAULT_TIMEOUT } from "../shared/pulsars.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The Blueprints of the Protos of the demo (ADR 0033), as nebula proto blueprint shows and exports them: each one valid,
// written by the export from the state of its Proto, never with a value.

/** The Blueprint of each Proto that has one. */
export type DemoBlueprints = Record<string, Blueprint>;

/**
 * The Blueprints the demo starts with: shop has one, written by hand with a generated variable and a default, which
 * declares a variable its .env lacks, and lacks one of its .env.
 */
export function seedBlueprints(): DemoBlueprints {
  return {
    shop: {
      version: 1,
      env: [
        { name: "DATABASE_URL", description: "The address of the database of the compose file.", mode: "default", default: "postgres://shop@db:5432/shop" },
        { name: "STRIPE_SECRET_KEY", description: "A key of the test mode of Stripe.", mode: "provide", default: null },
        { name: "SESSION_SECRET", description: null, mode: "generate", default: null },
        { name: "SMTP_URL", description: "The mail server, brought by the last pull: its .env lacks it.", mode: "provide", default: null },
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
    unexported: unexported(state, proto),
  };
}

/** The defaults of the settings of a Pulsar the Blueprint does not carry, as the CLI gives them. */
const PULSAR_DEFAULTS: Record<UnexportedPulsarSetting, unknown> = { model: "default", max_turns: DEFAULT_MAX_TURNS, timeout: DEFAULT_TIMEOUT, modify: false };

/** The Pulsars of a Proto whose settings an export leaves out, as nebula proto blueprint show --json names them. */
function unexported(state: DemoState, proto: string): UnexportedPulsar[] {
  return state.pulsars
    .filter((pulsar) => pulsar.proto === proto)
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((pulsar) => ({
      pulsar: pulsar.name,
      settings: (Object.keys(PULSAR_DEFAULTS) as UnexportedPulsarSetting[]).filter(
        (setting) => pulsar[setting] !== undefined && pulsar[setting] !== PULSAR_DEFAULTS[setting],
      ),
    }))
    .filter((entry) => entry.settings.length > 0);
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

/** The options of nebula proto blueprint declare, and the default it reads on its input. */
export interface DemoDeclaration {
  /** The variable to declare; undefined with --from-env. */
  variable: string | undefined;
  mode: string;
  description: string | undefined;
  notSecret: boolean;
  fromEnv: boolean;
  input: string;
}

/**
 * Declares a variable in the Blueprint of a Proto with its mode, a default only marked as no secret, or the names of its
 * .env it does not declare yet, as nebula proto blueprint declare does; creates it without one. Status 3 when the
 * Blueprint changed since it was read.
 */
export function declareBlueprint(state: DemoState, name: string, expected: string, declaration: DemoDeclaration): string {
  if (!state.protos.some((candidate) => candidate.name === name)) throw new DemoError(`no Proto named '${name}' in /home/dev/protos: see nebula proto list`);
  if (declaration.fromEnv === (declaration.variable !== undefined)) throw new DemoError("give the name of a variable to declare, or --from-env for those of the .env");
  state.blueprints ??= {};
  const current = state.blueprints[name];
  if (digest(current) !== expected) throw new DemoError(`${pathOf(name)} changed since it was read, by the session of ${name} maybe: read it again`, 3);
  const blueprint: Blueprint = current
    ? { ...current, env: current.env.map((variable) => ({ ...variable })) }
    : { version: 1, env: [], mcp_tokens: [], previews: [], pulsars: [], memory_max: null, privileged: null };
  let added: string[];
  if (declaration.fromEnv) {
    const declared = new Set(blueprint.env.map((variable) => variable.name));
    added = (state.env[name]?.variables ?? []).map(([variable]) => variable).filter((variable) => !declared.has(variable));
    blueprint.env.push(...added.map((variable) => ({ name: variable, description: null, mode: "provide" as const, default: null })));
  } else {
    const variable = declaration.variable!;
    if (!ENV_NAME.test(variable)) throw new DemoError(`invalid name of variable '${variable}': letters, digits and _, not starting with a digit`);
    if (!(BLUEPRINT_ENV_MODES as readonly string[]).includes(declaration.mode)) throw new DemoError(`invalid mode ${declaration.mode}`);
    const mode = declaration.mode as BlueprintEnvMode;
    const value = declaration.input.replace(/\n$/, "");
    if (mode === "default" && !declaration.notSecret) {
      throw new DemoError("a default is written in the Blueprint, which its author commits: give one only for a value that is no secret, with --not-secret");
    }
    if (mode === "default" && !isEnvValue(value)) throw new DemoError("a value of the .env is one line: it holds no line break");
    const known = blueprint.env.find((each) => each.name === variable);
    const entry = {
      name: variable,
      description: declaration.description?.trim() ? declaration.description : (known?.description ?? null),
      mode,
      default: mode === "default" ? value : null,
    };
    if (known) Object.assign(known, entry);
    else blueprint.env.push(entry);
    added = [variable];
  }
  if (added.length || current === undefined) state.blueprints[name] = blueprint;
  if (!declaration.fromEnv) return `Declared ${added[0]} in ${pathOf(name)}; not committed\n`;
  if (added.length) return `Declared ${added.length} variables of the .env in ${pathOf(name)}, each to provide, without a value: ${added.join(", ")}; not committed\n`;
  return `${pathOf(name)} declares every variable of the .env already: nothing changed\n`;
}

/** After the deletion of a Proto: its Blueprint goes with its folder. */
export function forgetProtoBlueprint(state: DemoState, proto: string) {
  if (state.blueprints) delete state.blueprints[proto];
}
