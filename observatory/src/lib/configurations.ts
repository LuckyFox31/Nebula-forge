// What the page Configurations and the Configurations tab of a Proto compute from what the CLI lists
// (spec #195, mockup Config): the sessions to restart after a change, the sources of Skills with a newer
// commit, the tokens of an MCP server, the plugins an update would change. Pure, without Vue: tested in
// test/configurations.test.ts.
import { NURSERY } from "../../shared/activity.ts";
import type { McpServer } from "../../shared/mcp.ts";
import { newerVersion, type InstalledPlugin } from "../../shared/plugins.ts";
import type { Nursery, Proto } from "../../shared/protos.ts";
import { hasNewer, type InstalledSkill } from "../../shared/skills.ts";

/** A Claude session that started before the last change of a configuration it reads. */
export interface RestartSession {
  /** The name of its Proto, or NURSERY. */
  name: string;
  nursery: boolean;
}

/**
 * The sessions that must restart to read the last change of the configuration of Claude: the Nursery
 * first, then the Protos by name. Of a Proto (only), its session alone. Nothing restarts by itself.
 */
export function restartSessions(protos: readonly Proto[], nursery: Nursery | null, only?: string): RestartSession[] {
  const sessions: RestartSession[] = [];
  if (only === undefined && nursery?.restartNeeded) sessions.push({ name: NURSERY, nursery: true });
  const names = protos
    .filter((proto) => proto.restartNeeded && (only === undefined || proto.name === only))
    .map((proto) => proto.name)
    .sort((a, b) => a.localeCompare(b));
  return [...sessions, ...names.map((name) => ({ name, nursery: false }))];
}

/** A source of Skills whose current commit differs from the one some of its Skills are frozen at. */
export interface NewerSource {
  /** owner/repository. */
  source: string;
  /** The current commit of the source, as the check read it. */
  latest: string;
  /** How many Skills of the level an update of the source would change. */
  count: number;
}

/** The sources with a newer commit, in the order of the list, each once. */
export function newerSources(skills: readonly InstalledSkill[]): NewerSource[] {
  const found = new Map<string, NewerSource>();
  for (const skill of skills) {
    if (!skill.source || !hasNewer(skill)) continue;
    const known = found.get(skill.source);
    if (known) known.count += 1;
    else found.set(skill.source, { source: skill.source, latest: skill.latest!, count: 1 });
  }
  return [...found.values()];
}

/** The tokens of Nebula of an MCP server: missing (one has no value), set (all have one, count) or none. */
export type TokenState = { kind: "missing"; count: number } | { kind: "set"; count: number } | { kind: "none" };

export function tokenState(server: Pick<McpServer, "variables" | "missing">): TokenState {
  const tokens = server.variables.filter((variable) => variable.token);
  if (server.missing) return { kind: "missing", count: tokens.filter((variable) => !variable.present).length };
  return tokens.length ? { kind: "set", count: tokens.length } : { kind: "none" };
}

/** The installed plugins an update would change: those whose marketplace offers another version. */
export function updatablePlugins(plugins: readonly InstalledPlugin[]): InstalledPlugin[] {
  return plugins.filter((plugin) => newerVersion(plugin) !== null);
}
