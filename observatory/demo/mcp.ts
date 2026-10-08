import { createHash } from "node:crypto";
import { MCP_NAME, MCP_TYPES, type McpConfig, type McpServerConfig, type McpTokens, referencedVariables, serverType, TOKEN_NAME, TOKEN_PREFIX, tokenValueError } from "../shared/mcp.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The MCP servers of the demo, as nebula config mcp shows and changes them (ADR 0022): global or of a
// Proto, their tokens apart in a file of the same level, never shown, with the same checks and refusals.

/** The servers of each level: "" for the global one, else the name of the Proto; absent without any. */
export type DemoMcp = Record<string, Record<string, McpServerConfig>>;

/** The tokens of each level by name, keyed as the servers: the global ones, which every enclosure gets, and those of each Proto. */
export type DemoTokens = Record<string, Record<string, string>>;

/** The servers the demo starts with: a global one whose token is missing, as after a restore, and one of shop. */
export function seedMcp(): { mcp: DemoMcp; tokens: DemoTokens } {
  return {
    mcp: {
      "": {
        linear: { type: "http", url: "https://mcp.linear.app/mcp", headers: { Authorization: "Bearer ${NEBULA_MCP_LINEAR}" } },
        playwright: { type: "stdio", command: "npx", args: ["-y", "@playwright/mcp@latest", "--headless"] },
      },
      shop: {
        postgres: {
          type: "stdio",
          command: "npx",
          args: ["-y", "@modelcontextprotocol/server-postgres", "${NEBULA_MCP_SHOP_DATABASE_URL}"],
        },
      },
    },
    tokens: { shop: { NEBULA_MCP_SHOP_DATABASE_URL: "postgres://demo:demo@localhost:5432/shop" } },
  };
}

/** The servers of a level, as nebula config mcp show prints them: never a token. */
export function showMcp(state: DemoState, proto: string | null): McpConfig {
  checkProto(state, proto);
  const servers = state.mcp[proto ?? ""];
  // A server of a Proto finds the global tokens too, as its enclosure gets them; a global one never those of a Proto.
  const tokens = { ...state.tokens[""], ...(proto === null ? {} : state.tokens[proto]) };
  return {
    level: proto === null ? "global" : "proto",
    proto,
    path: proto === null ? "/home/dev/.claude.json" : `/home/dev/protos/${proto}/.mcp.json`,
    sha256: digest(servers),
    error: null,
    committed: proto === null ? null : false,
    servers: Object.entries(servers ?? {}).map(([name, config]) => {
      const variables = referencedVariables(config).map((variable) => ({
        name: variable,
        token: TOKEN_NAME.test(variable),
        present: TOKEN_NAME.test(variable) ? variable in tokens : variable === "HOME",
      }));
      return { name, config, variables, missing: variables.some((variable) => !variable.present) };
    }),
    tokens_file: proto === null ? "/home/dev/.config/nebula/mcp.env" : `/home/dev/.config/nebula/mcp/${proto}.env`,
  };
}

/** Sets (server) or removes (null) a server, as nebula config mcp set and remove do: status 3 when the servers changed since read. */
export function changeMcp(state: DemoState, proto: string | null, name: string, expected: string, given: string | null, isNew = false): string {
  checkProto(state, proto);
  const level = proto ?? "";
  const path = showMcp(state, proto).path;
  let server: McpServerConfig | null = null;
  let tokens: McpTokens = {};
  if (given !== null) {
    let parsed: { server?: unknown; tokens?: unknown };
    try {
      parsed = JSON.parse(given) as typeof parsed;
    } catch {
      throw new DemoError("what was read on stdin is no JSON");
    }
    server = checkServer(name, parsed.server);
    tokens = checkTokens(name, server, parsed.tokens ?? {});
  }
  if (digest(state.mcp[level]) !== expected) throw new DemoError(`the MCP servers of ${path} changed since they were read: read them again`, 3);
  const servers = { ...(state.mcp[level] ?? {}) };
  if (isNew && name in servers) throw new DemoError(`an MCP server named '${name}' is already in ${path}: edit it instead`);
  if (server === null) {
    if (!(name in servers)) throw new DemoError(`no MCP server named '${name}' in ${path}`);
    delete servers[name];
  } else {
    servers[name] = server;
  }
  state.mcp[level] = servers;
  const levelTokens = { ...state.tokens[level] };
  for (const [token, value] of Object.entries(tokens)) {
    if (value === null) delete levelTokens[token];
    else levelTokens[token] = value;
  }
  state.tokens[level] = levelTokens;
  forgetTokens(state, level);
  const done = server === null ? `Removed the MCP server ${name} from ${path}` : `Wrote the MCP server ${name} in ${path}`;
  return proto === null
    ? `${done}: every Claude session reads it once restarted, the Nursery and the Pulsars included\n`
    : `${done}, not committed: the session of ${proto} reads it once restarted, its Pulsars once committed and pushed\n`;
}

/** After the deletion of a Proto: its servers go with its folder, and its tokens. */
export function forgetProtoMcp(state: DemoState, proto: string) {
  delete state.mcp[proto];
  delete state.tokens[proto];
}

/** The tokens of a level no server of that level references any more go. */
function forgetTokens(state: DemoState, level: string) {
  const referenced = new Set(referencedVariables(state.mcp[level] ?? {}));
  const tokens = state.tokens[level] ?? {};
  for (const token of Object.keys(tokens)) if (!referenced.has(token)) delete tokens[token];
}

function checkServer(name: string, server: unknown): McpServerConfig {
  if (!MCP_NAME.test(name)) throw new DemoError(`invalid name of MCP server '${name}': use letters, digits, - and _, up to 64`);
  if (typeof server !== "object" || server === null || Array.isArray(server)) throw new DemoError(`the MCP server ${name} is no JSON object`);
  const config = server as McpServerConfig;
  const type = serverType(config);
  if (!(MCP_TYPES as readonly string[]).includes(type)) throw new DemoError(`the type of the MCP server ${name} must be one of ${MCP_TYPES.join(", ")}`);
  if (type === "stdio" && !config.command?.trim()) throw new DemoError(`the MCP server ${name} needs a command`);
  if (type !== "stdio" && !/^https?:\/\/./.test(config.url ?? "")) throw new DemoError(`the MCP server ${name} needs the url of the server, https://…`);
  return config;
}

function checkTokens(name: string, server: McpServerConfig, tokens: unknown): McpTokens {
  if (typeof tokens !== "object" || tokens === null || Array.isArray(tokens)) throw new DemoError("tokens must be a JSON object, a value or null by name");
  const referenced = referencedVariables(server);
  for (const [token, value] of Object.entries(tokens)) {
    if (!TOKEN_NAME.test(token)) throw new DemoError(`invalid token name '${token}': a token of Nebula is named ${TOKEN_PREFIX}…, in capitals, digits and _`);
    if (!referenced.includes(token)) throw new DemoError(`the token ${token} is not referenced by the MCP server ${name}: write \${${token}} where it goes`);
    if (value === null) continue;
    if (typeof value !== "string") throw new DemoError(`the value of the token ${token} must be a string`);
    const error = tokenValueError(value);
    if (error === "empty") throw new DemoError(`the value of the token ${token} is empty: remove it with null instead`);
    if (error === "newline") throw new DemoError(`the value of the token ${token} holds a new line or a NUL: an environment file cannot hold it`);
  }
  return tokens as McpTokens;
}

function checkProto(state: DemoState, proto: string | null) {
  if (proto !== null && !state.protos.some((candidate) => candidate.name === proto)) {
    throw new DemoError(`no Proto named '${proto}' in /home/dev/protos: see nebula proto list`);
  }
}

function digest(servers: Record<string, McpServerConfig> | undefined): string {
  return servers === undefined ? "none" : createHash("sha256").update(JSON.stringify(servers)).digest("hex");
}
