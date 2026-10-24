// What the tabs Volumes, Sharing, Variables and Charts of the page of a Proto show (spec #195, mockups Proto-volumes,
// Proto-sharing, Proto-variables, Proto-charts), apart from Vue: the line under a volume and its bar of ten squares,
// the term of the access of a Guest and the other Protos it opens, the rows of the .env with the mode the Blueprint
// gives each variable (and those it declares that the .env lacks), the figures of the Blueprint card, and which
// drawing stands for a Chart on its card. Pure, so that it is tested without a component.
import type { Blueprint, BlueprintEnvMode } from "../../shared/blueprint.ts";
import { RUNNING_STATES, type Volume } from "../../shared/docker.ts";
import type { ProtoEnv } from "../../shared/env.ts";
import { type Guest, isActive } from "../../shared/guests.ts";
import { barCells } from "./volume-map.ts";

/** The squares of the bar beside the size of a volume of a Proto: its largest volume fills them. */
export const VOLUME_BAR_CELLS = 10;

/** Who has a volume, as the line under its name says it: its containers and their state, or none. */
export interface VolumeUse {
  /** The names of the containers that have it, running or stopped; empty when none has it. */
  containers: string[];
  /** running when a running container has it (the CLI then refuses to delete it), else the state of the first; null without one. */
  state: string | null;
}

export function volumeUse(volume: Volume): VolumeUse {
  const running = volume.containers.find((container) => RUNNING_STATES.includes(container.state));
  return {
    containers: volume.containers.map((container) => container.name),
    state: running?.state ?? volume.containers[0]?.state ?? null,
  };
}

/** The squares lit for each volume of a Proto, by its name: its largest volume lights them all, an unknown size none. */
export function volumeBars(volumes: Volume[], cells = VOLUME_BAR_CELLS): Record<string, number> {
  const largest = Math.max(0, ...volumes.map((volume) => volume.size ?? 0));
  return Object.fromEntries(volumes.map((volume) => [volume.name, barCells(volume.size, largest, cells)]));
}

/** The term of the access of a Guest, as its chip on the tab Sharing tells it. */
export type GuestTerm = { kind: "permanent" } | { kind: "until"; at: number } | { kind: "ended"; at: number };

export function guestTerm(guest: Guest, now: number): GuestTerm {
  if (guest.expiresAt === null) return { kind: "permanent" };
  const at = Date.parse(guest.expiresAt);
  return isActive(guest, now) ? { kind: "until", at } : { kind: "ended", at };
}

/** The other Protos a Guest of a Proto opens, sorted: "also on blog", or none ("only shop"). */
export function otherProtos(guest: Guest, proto: string): string[] {
  return guest.protos.filter((name) => name !== proto).sort();
}

/** A row of the tab Variables: a variable of the .env, or one its Blueprint declares that the .env lacks. */
export interface VariableRow {
  name: string;
  /** How the Blueprint gives it its value at an installation; null when it does not declare it. */
  mode: BlueprintEnvMode | null;
  /** set: a value; empty: an empty value; missing: declared by the Blueprint, absent from the .env. */
  state: "set" | "empty" | "missing";
}

/** The rows of the tab Variables: the .env in the order of the file, then what the Blueprint declares that it lacks. */
export function variableRows(env: ProtoEnv | null, blueprint: Blueprint | null): VariableRow[] {
  if (!env) return [];
  const modes = new Map((blueprint?.env ?? []).map((variable) => [variable.name, variable.mode]));
  const present = new Set(env.variables.map((variable) => variable.name));
  const rows: VariableRow[] = env.variables.map((variable) => ({
    name: variable.name,
    mode: modes.get(variable.name) ?? null,
    state: variable.empty ? "empty" : "set",
  }));
  for (const variable of blueprint?.env ?? []) {
    if (!present.has(variable.name)) rows.push({ name: variable.name, mode: variable.mode, state: "missing" });
  }
  return rows;
}

/** The figures of the Blueprint card: the variables it declares, and those of the .env it does not declare yet. */
export function blueprintFigures(blueprint: Blueprint | null, env: ProtoEnv | null): { declared: number; undeclared: number } {
  const declared = new Set((blueprint?.env ?? []).map((variable) => variable.name));
  return {
    declared: declared.size,
    undeclared: (env?.variables ?? []).filter((variable) => !declared.has(variable.name)).length,
  };
}

/** How many drawings stand for the Charts on their cards: Nebula reads no Chart to list them, so one is picked by name. */
export const CHART_SKETCHES = 3;

/** The drawing of the card of a Chart: the same for the same name, from 0 to CHART_SKETCHES - 1. */
export function chartSketch(name: string): number {
  let hash = 0;
  for (const character of name) hash = (hash * 31 + character.codePointAt(0)!) % 65_521;
  return hash % CHART_SKETCHES;
}
