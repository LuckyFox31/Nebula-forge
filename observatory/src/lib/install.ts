import type { BlueprintVariable } from "../../shared/blueprint";
import type { McpConfig } from "../../shared/mcp";
import type { PlanToken } from "../../shared/repositories";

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
