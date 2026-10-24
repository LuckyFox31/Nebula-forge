import { createHash, randomInt } from "node:crypto";
import { ENV_NAME, GENERATED_LENGTH, isEnvValue, type ProtoEnv } from "../shared/env.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The variables of the Protos of the demo, as nebula proto env shows and changes them: the .env of each Proto, its
// values revealed one at a time, with the same checks and refusals.

/** The .env of a Proto of the demo. */
export interface DemoEnv {
  /** Its variables, in the order of the file: [name, value]. */
  variables: [string, string][];
  /** When it last changed, in milliseconds since the epoch. */
  changed: number;
  /** Whether a running container of the Proto started before that change. */
  restartNeeded: boolean;
}

/** The .env of each Proto that has one. */
export type DemoEnvs = Record<string, DemoEnv>;

const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";

/**
 * The variables the demo starts with: shop has its database, a key and an empty one, changed after its containers
 * started (its tab Variables shows Restart needed, as the mockup); atlas a key.
 */
export function seedEnv(now: number): DemoEnvs {
  return {
    shop: {
      variables: [
        ["DATABASE_URL", "postgres://shop:demo-password@db:5432/shop"],
        ["STRIPE_SECRET_KEY", "sk_test_4eC39HqLyjWDarjtT1zdp7dc"],
        ["SESSION_SECRET", "Xq3vN8pL2mR7sT1wY6zB4cF9hJ0kD5gA"],
        ["DEBUG", ""],
      ],
      changed: now - 3 * 24 * 60 * 60 * 1000,
      restartNeeded: true,
    },
    atlas: {
      variables: [["MAPBOX_TOKEN", "pk.demo.eyJ1IjoibmVidWxhIn0"]],
      changed: now - 9 * 24 * 60 * 60 * 1000,
      restartNeeded: false,
    },
  };
}

function digest(env: DemoEnv | undefined): string {
  return env === undefined ? "none" : createHash("sha256").update(JSON.stringify(env.variables)).digest("hex");
}

function pathOf(proto: string): string {
  return `/home/dev/protos/${proto}/.env`;
}

/** The .env of a Proto, as nebula proto env show --json prints it: never a value. */
export function showEnv(state: DemoState, proto: string): ProtoEnv {
  const env = state.env[proto];
  return {
    proto,
    path: pathOf(proto),
    sha256: digest(env),
    variables: (env?.variables ?? []).map(([name, value]) => ({ name, empty: value === "" })),
    changed: env === undefined ? null : new Date(env.changed).toISOString().replace(/\.\d+Z$/, "Z"),
    restart_needed: env?.restartNeeded ?? false,
  };
}

/** The value of one variable, as nebula proto env reveal --json prints it. */
export function revealEnv(state: DemoState, proto: string, name: string): { name: string; value: string } {
  const found = state.env[proto]?.variables.find(([candidate]) => candidate === name);
  if (!found) throw new DemoError(`${proto} has no variable ${name} in ${pathOf(proto)}: see nebula proto env show ${proto}`);
  return { name, value: found[1] };
}

/**
 * Sets (value), generates or removes a variable, as nebula proto env set, generate and remove do: status 3 when the
 * .env changed since it was read. Its running containers read it once recreated.
 */
export function changeEnv(state: DemoState, verb: string, proto: string, name: string, expected: string, now: number, input = "", length: number = GENERATED_LENGTH.default): string {
  if (!ENV_NAME.test(name)) throw new DemoError(`invalid name of variable '${name}': letters, digits and _, not starting with a digit`);
  const value = verb === "set" ? input.replace(/\n$/, "") : verb === "generate" ? Array.from({ length }, () => ALPHABET[randomInt(ALPHABET.length)]).join("") : null;
  if (value !== null && !isEnvValue(value)) throw new DemoError("a value of the .env is one line: it holds no line break");
  const current = state.env[proto];
  if (digest(current) !== expected) throw new DemoError(`${pathOf(proto)} changed since it was read, by the session of ${proto} maybe: read it again`, 3);
  const variables = [...(current?.variables ?? [])];
  const index = variables.findIndex(([candidate]) => candidate === name);
  if (value === null) {
    if (index < 0) throw new DemoError(`${proto} has no variable ${name} in ${pathOf(proto)}`);
    variables.splice(index, 1);
  } else if (index < 0) {
    variables.push([name, value]);
  } else {
    variables[index] = [name, value];
  }
  const running = state.protos.find((candidate) => candidate.name === proto)?.status !== "stopped";
  state.env[proto] = { variables, changed: now, restartNeeded: running };
  const done = verb === "set" ? "Set" : verb === "generate" ? `Generated a value of ${length} characters for` : "Removed";
  return `${done} ${name} in ${pathOf(proto)}, not committed: the containers of ${proto} read it once recreated (nebula proto restart ${proto})\n`;
}

/** After a start, a restart or a stop of the whole Proto: no running container is older than its .env any more. */
export function envApplied(state: DemoState, proto: string) {
  const env = state.env[proto];
  if (env) env.restartNeeded = false;
}

/** After the deletion of a Proto: its .env goes with its folder. */
export function forgetProtoEnv(state: DemoState, proto: string) {
  delete state.env[proto];
}
