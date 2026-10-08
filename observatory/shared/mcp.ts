// Shared by the server and the interface: the MCP servers of Claude of a level (ADR 0022), as nebula
// config mcp show gives them (nebula config mcp --help). Their tokens are never part of them: a server
// refers to a token by ${NEBULA_MCP_...}, whose value is in a tokens file of Nebula alone, of the same level:
// the global one, which every enclosure gets, or that of the Proto, which its enclosure alone gets.

/** A variable a server references, ${VAR} without a default. */
export interface McpVariable {
  name: string;
  /** Whether it is a token of Nebula (NEBULA_MCP_...), in a tokens file. */
  token: boolean;
  /** Whether it has a value: in the tokens file of its level, or of a Proto in the global one too; or else in the environment. Never the value itself. */
  present: boolean;
}

/** A server as Claude Code reads it: a command, or the URL of a remote one; other keys are kept as written. */
export type McpServerConfig = Record<string, unknown> & {
  type?: string;
  command?: string;
  args?: string[];
  env?: Record<string, string>;
  url?: string;
  headers?: Record<string, string>;
};

export interface McpServer {
  name: string;
  config: McpServerConfig;
  variables: McpVariable[];
  /** Whether a variable has no value: "token missing", after a restore for instance. */
  missing: boolean;
}

/** What nebula config mcp show prints of a level. */
export interface McpConfig {
  level: "global" | "proto";
  proto: string | null;
  /** ~/.claude.json (its servers only), or the .mcp.json of the Proto. */
  path: string;
  /** What a change expects: of the .mcp.json of a Proto, or of the servers of ~/.claude.json; "none" without them. */
  sha256: string;
  /** Why the servers cannot be read; null otherwise. */
  error: string | null;
  /** Of a Proto: whether its .mcp.json is committed as it is on disk; null for the global level. */
  committed: boolean | null;
  servers: McpServer[];
  /** Where the tokens of the level are: the global file, or that of the Proto. */
  tokens_file: string;
}

/** The tokens of a change, by name: a value sets or replaces one, null removes it, absent keeps it. */
export type McpTokens = Record<string, string | null>;

/** The transports of a server: a command, or a remote one. */
export const MCP_TYPES = ["stdio", "http", "sse"] as const;
export type McpType = (typeof MCP_TYPES)[number];

/** A name of server, as the CLI takes it. */
export const MCP_NAME = /^[A-Za-z0-9_-]{1,64}$/;

/** The name of a token of Nebula: never a variable of the sessions or of Claude Code (ADR 0022). */
export const TOKEN_PREFIX = "NEBULA_MCP_";
export const TOKEN_NAME = /^NEBULA_MCP_[A-Z0-9_]+$/;

/** How a field refers to a token, as the interface shows it: never inside a message, which reads braces itself. */
export const TOKEN_EXAMPLE = "${NEBULA_MCP_…}";

/** The route of the MCP servers of a level in the API: global with no Proto. */
export function mcpPath(proto: string | null): string {
  return proto === null ? "/configurations/global/mcp" : `/configurations/protos/${encodeURIComponent(proto)}/mcp`;
}

/** The type of a server: stdio when it has a command and no type, as Claude Code reads it. */
export function serverType(config: McpServerConfig): string {
  return config.type ?? (config.command !== undefined ? "stdio" : "");
}

/** The variables ${VAR} without a default a value references, in order, each once: as the CLI finds them. */
export function referencedVariables(value: unknown): string[] {
  const names: string[] = [];
  const visit = (item: unknown) => {
    if (typeof item === "string") {
      for (const match of item.matchAll(/\$\{([A-Za-z_][A-Za-z0-9_]*)(:-[^}]*)?\}/g)) if (match[2] === undefined) names.push(match[1]!);
    } else if (Array.isArray(item)) item.forEach(visit);
    else if (typeof item === "object" && item !== null) Object.values(item).forEach(visit);
  };
  visit(value);
  return [...new Set(names)];
}

/** The tokens of Nebula a server references. */
export function referencedTokens(config: McpServerConfig): string[] {
  return referencedVariables(config).filter((name) => TOKEN_NAME.test(name));
}

/** The token a field of a server suggests: NEBULA_MCP_<SERVER>_<KEY>, in capitals. */
export function suggestedToken(server: string, key: string): string {
  const part = (text: string) => text.toUpperCase().replace(/[^A-Z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  return [TOKEN_PREFIX + part(server), part(key)].filter(Boolean).join("_");
}

/** Why a token cannot be given, as the CLI refuses it; null when it can. */
export function tokenValueError(value: string): "empty" | "newline" | null {
  if (value === "") return "empty";
  return /[\n\r\0]/.test(value) ? "newline" : null;
}
