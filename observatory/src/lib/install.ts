import type { BlueprintVariable } from "../../shared/blueprint";
import type { McpConfig } from "../../shared/mcp";
import type { PlanPreview, PlanToken, SelectedPreview } from "../../shared/repositories";

// The values the review screen of an installation asks for (spec #174): the variables of the Blueprint of the repository
// and the MCP tokens of its servers. They go to the CLI once, in the selection, never kept by Nebula: running their step
// again asks for them again.

/** The values the form starts with: the default of each variable that has one, changeable; nothing for the others. */
export function initialEnv(variables: BlueprintVariable[], typed: Record<string, string> = {}): Record<string, string> {
  return Object.fromEntries(
    variables.filter((variable) => variable.mode !== "generate").map((variable) => [variable.name, typed[variable.name] ?? variable.default ?? ""]),
  );
}

/** The variables to provide still without a value: the installation waits for them. */
export function missingVariables(variables: BlueprintVariable[], env: Record<string, string>): string[] {
  return variables.filter((variable) => variable.mode === "provide" && !env[variable.name]).map((variable) => variable.name);
}

/** The variables the selection gives: those of the form, a default left as it is and a generated one left to the CLI. */
export function selectedEnv(variables: BlueprintVariable[], env: Record<string, string>): Record<string, string> {
  return Object.fromEntries(
    variables
      .filter((variable) => variable.mode !== "generate" && variable.name in env && !(variable.mode === "default" && env[variable.name] === variable.default))
      .map((variable) => [variable.name, env[variable.name]!]),
  );
}

/** The tokens the selection gives: those typed, an empty one left out, to set later in Configurations. */
export function selectedTokens(tokens: PlanToken[], values: Record<string, string>): Record<string, string> {
  return Object.fromEntries(tokens.filter((token) => token.servers.length > 0 && values[token.name]).map((token) => [token.name, values[token.name]!]));
}

/**
 * The tokens a Proto created by an installation still misses, from its MCP servers as nebula config mcp show gives them,
 * with the description its Blueprint gives each: to run the step of the tokens again.
 */
export function missingTokens(mcp: McpConfig, described: { name: string; description: string | null }[]): PlanToken[] {
  const servers = new Map<string, string[]>();
  for (const server of mcp.servers) {
    for (const variable of server.variables) {
      if (variable.token && !variable.present) servers.set(variable.name, [...(servers.get(variable.name) ?? []), server.name]);
    }
  }
  return [...servers].map(([name, names]) => ({
    name,
    description: described.find((token) => token.name === name)?.description ?? null,
    servers: names,
    global: false,
  }));
}

/** A Preview of the Blueprint as the review shows it: ticked or not, on the subdomain its owner may change. */
export interface PreviewChoice {
  service: string;
  port: number | null;
  /** The one the plan suggests. */
  suggested: string;
  subdomain: string;
  ticked: boolean;
  /** Whether its suggestion comes from the name of the Proto, and which Preview it is. */
  afterProto: boolean;
}

/** accept: the ceiling the Blueprint suggests; change: the size typed; refuse: the default ceiling of Nebula. */
export type MemoryMode = "accept" | "change" | "refuse";

/** The Previews the form starts with: each ticked, on its suggested subdomain. */
export function initialPreviews(previews: PlanPreview[]): PreviewChoice[] {
  return previews.map((preview) => ({ service: preview.service, port: preview.port, suggested: preview.subdomain, subdomain: preview.subdomain, ticked: true, afterProto: preview.after_proto }));
}

/** The Previews once the Proto has another name: those suggested after it follow it, but for a subdomain changed since. */
export function renamedPreviews(choices: PreviewChoice[], proto: string): PreviewChoice[] {
  return choices.map((choice, index) => {
    if (!choice.afterProto) return choice;
    const suggested = index === 0 ? proto : `${proto}-${choice.service}`;
    return { ...choice, suggested, subdomain: choice.subdomain === choice.suggested ? suggested : choice.subdomain };
  });
}

/** The Previews the selection gives: true when each is ticked on its suggested subdomain, else those ticked. */
export function selectedPreviews(choices: PreviewChoice[]): true | SelectedPreview[] {
  if (choices.every((choice) => choice.ticked && choice.subdomain.trim() === choice.suggested)) return true;
  return choices
    .filter((choice) => choice.ticked)
    .map((choice) => ({ service: choice.service, subdomain: choice.subdomain.trim() === choice.suggested ? null : choice.subdomain.trim() }));
}

/** The Previews ticked, each with the subdomain it would be exposed on: what the CLI checks before the installation. */
export function checkedPreviews(choices: PreviewChoice[]): SelectedPreview[] {
  return choices.filter((choice) => choice.ticked).map((choice) => ({ service: choice.service, subdomain: choice.subdomain.trim() }));
}

/** The ceiling of memory the selection gives. */
export function selectedMemory(mode: MemoryMode, size: string): boolean | string {
  return mode === "accept" ? true : mode === "refuse" ? false : size.trim();
}
