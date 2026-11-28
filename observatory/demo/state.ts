import { createHash } from "node:crypto";
import { closeSync, openSync, readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
import type { CleanEstimate, Volume } from "../shared/docker.ts";
import type { GuestsState } from "../shared/guests.ts";
import type { CliProto } from "../shared/protos.ts";
import type { CliPulsar, PulseReport } from "../shared/pulsars.ts";
import type { InstalledSkill } from "../shared/skills.ts";
import type { DemoConfigs } from "./claude-config.ts";
import type { DemoMcp, DemoTokens } from "./mcp.ts";
import type { DemoPlugins } from "./plugins.ts";
import type { DemoEnvs } from "./env.ts";
import type { ConnectionKind, ConnectionLevel, DisconnectedAccount, GithubConnection } from "../shared/github.ts";
import type { InstallResult } from "../shared/repositories.ts";
import type { DemoRepository } from "./repositories.ts";
import type { DemoBlueprints } from "./blueprint.ts";
import type { DemoCharts } from "./charts.ts";

// The state of the demo mode: what the demo nebula CLI reads and changes, kept in one JSON file
// (NEBULA_DEMO_STATE) since the CLI runs once per call, as the real one does. Never part of a build.

/** A Proto of the demo: as nebula proto list --json gives it, with the ports of its services. */
export interface DemoProto extends CliProto {
  /** The TCP ports each service declares, by service: what nebula proto expose --propose reads. */
  ports: Record<string, number[]>;
}

/** A Pulsar of the demo: next is computed when it is listed. */
export type DemoPulsar = Omit<CliPulsar, "next">;

export interface DemoState {
  protos: DemoProto[];
  nursery: { session: string; session_started: string | null };
  volumes: Volume[];
  clean: CleanEstimate;
  /** The bytes the cleans of the demo freed since it started: taken off its disk; absent from a state of before. */
  freed?: number;
  pulsars: DemoPulsar[];
  /** Whether all the Pulsars are paused. */
  paused: boolean;
  /** Every Pulse, with its output, in any order. */
  pulses: PulseReport[];
  /** The Skills, global and of the Protos, as nebula skill list gives them. */
  skills: InstalledSkill[];
  /** The CLAUDE.md and settings.json of each level, as nebula config shows them. */
  configs: DemoConfigs;
  /** The MCP servers of each level, as nebula config mcp shows them. */
  mcp: DemoMcp;
  /** The tokens of the MCP servers of each level by name: never shown, as in the tokens files of Nebula. */
  tokens: DemoTokens;
  /** The marketplaces and plugins of each level, as nebula config plugin shows them. */
  plugins: DemoPlugins;
  /** The .env of each Proto that has one, as nebula proto env shows it. */
  env: DemoEnvs;
  /** The repositories of the organization of the Protos, and what each brings to its installation (spec #174). */
  repositories: DemoRepository[];
  /** The result of the installation of each Proto installed from its repository, while it keeps one. */
  installs: Record<string, InstallResult>;
  /**
   * When the last installation of each Proto ran, and its steps before it (null for a new one): nebula proto install
   * --progress of the demo shows its steps end one after the other from then on (ticket #208); absent from a state of
   * before.
   */
  installing?: Record<string, { at: number; before: InstallResult["steps"] | null }>;
  /** The Blueprint of each Proto that has one, as nebula proto blueprint shows it; absent from a state of before. */
  blueprints?: DemoBlueprints;
  /** The Charts of each Proto that has some, as nebula chart shows them; absent from a state of before. */
  charts?: DemoCharts;
  /** The GitHub connections, as nebula github connection lists them, and those started; absent from a state of before. */
  connections?: GithubConnection[];
  disconnected?: DisconnectedAccount[];
  connectionStarts?: Record<string, { account: string; kind: ConnectionKind; level: ConnectionLevel; createRepositories: boolean; again?: string; organization?: boolean }>;
}

/** The time zone of the Nebula of the demo: that of its Pulsars. */
export const DEMO_TIMEZONE = "Europe/Paris";

/** The domain the Previews of the demo are served on. */
export const DEMO_DOMAIN = "example.com";

/**
 * Writes the state file of the Guests of the demo (NEBULA_DEMO_GUESTS) as nebula guests write does:
 * only over the file of that SHA-256 ("none": no file yet); false when it changed since it was read.
 */
export function writeDemoGuests(expected: string, text: string): boolean {
  const path = guestsPath();
  let current = "none";
  try {
    current = createHash("sha256").update(readFileSync(path)).digest("hex");
  } catch {
    // No file yet.
  }
  if (current !== expected) return false;
  writeFileSync(`${path}.tmp`, text);
  renameSync(`${path}.tmp`, path);
  return true;
}

/** Takes a deleted Proto out of the Guests of the demo, as the real CLI does: they stay, without it. */
export function unshareDemoProto(name: string) {
  const path = guestsPath();
  const text = readFileSync(path, "utf8");
  const state = JSON.parse(text) as GuestsState;
  for (const guest of state.guests) guest.protos = guest.protos.filter((proto) => proto !== name);
  delete state.protos[name];
  writeDemoGuests(createHash("sha256").update(text).digest("hex"), JSON.stringify(state, null, 2));
}

function guestsPath(): string {
  const path = process.env.NEBULA_DEMO_GUESTS;
  if (!path) throw new Error("NEBULA_DEMO_GUESTS is not set: the demo CLI runs in the demo mode only");
  return path;
}

export function readDemoState(path: string): DemoState {
  return JSON.parse(readFileSync(path, "utf8")) as DemoState;
}

/** Writes the whole state at once: a reader never sees half of it. */
export function writeDemoState(path: string, state: DemoState) {
  writeFileSync(`${path}.tmp`, JSON.stringify(state));
  renameSync(`${path}.tmp`, path);
}

/**
 * Changes the state under a lock: two actions of the Observatory may run at once, on two Protos, each
 * in its own process of the CLI, and neither may lose what the other wrote.
 */
export function updateDemoState<T>(path: string, change: (state: DemoState) => T): T {
  const lock = `${path}.lock`;
  const deadline = Date.now() + 10_000;
  for (;;) {
    try {
      closeSync(openSync(lock, "wx"));
      break;
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== "EEXIST" || Date.now() > deadline) throw error;
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 20);
    }
  }
  try {
    const state = readDemoState(path);
    const result = change(state);
    writeDemoState(path, state);
    return result;
  } finally {
    unlinkSync(lock);
  }
}
