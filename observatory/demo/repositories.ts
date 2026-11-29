import { randomInt } from "node:crypto";
import type { BlueprintCheck } from "../shared/blueprint.ts";
import { ENV_NAME, isEnvValue } from "../shared/env.ts";
import { TOKEN_NAME } from "../shared/mcp.ts";
import { MIN_PROTO_MEMORY } from "../shared/protos.ts";
import {
  INSTALL_STEPS,
  type InstallPlan,
  type InstallResult,
  type InstallSelection,
  type InstallStepName,
  type PlanPreview,
  type PlanToken,
  type Repository,
  type RepositoryAccount,
  type RepositoryList,
  type RepositoryStatus,
  type SelectedPreview,
  type SelectionCheck,
} from "../shared/repositories.ts";
import { DEMO_MEMORY } from "./data.ts";
import { DemoError } from "./errors.ts";
import { listConnections } from "./github.ts";
import { DEMO_DOMAIN, type DemoState } from "./state.ts";

// The repositories of the organization of the Protos and of the connected accounts (ADR 0035) in the demo, as nebula proto
// repositories lists them, and what each brings to its installation, as nebula proto install --plan reads it (spec #174):
// journal has a valid Blueprint, recipes an invalid one, kanban one of a newer version. An installation creates the Proto and runs its steps, writing the .env
// and the MCP tokens of the selection, never kept with the installation, creating the Pulsars of the Blueprint, paused
// unless ticked, and its request for a Privileged Proto, never granted; the step a repository names fails once, to show
// a step run again.

const ORGANIZATION = "nebula-protos";
const GITHUB = `https://github.com/${ORGANIZATION}`;
const COMMIT = "9b1e4f7a2c6d8e0f1a3b5c7d9e2f4a6b8c0d1e3f";

/** A repository of the demo: what GitHub says of it, what it brings, and the step its installation fails once. */
export interface DemoRepository {
  name: string;
  /** Its account, connected; that of the Protos without one. */
  account?: string;
  /** The Proto it was installed as, in a connected account, where that name is chosen. */
  proto?: string;
  description: string | null;
  archived: boolean;
  brings: Pick<InstallPlan, "claude_md" | "hooks" | "plugins" | "marketplaces" | "mcp_servers" | "skills" | "errors">;
  /** The check of its Blueprint; absent without one. */
  blueprint?: BlueprintCheck;
  /** The step that fails the first time it runs; absent for none. */
  fails?: InstallStepName;
  /** The services of its compose file, started by its installation; absent without one. */
  services?: string[];
}

/** A check of a Blueprint, valid unless errors are given. */
function blueprintCheck(fields: Partial<Omit<BlueprintCheck, "blueprint">> & { blueprint?: Partial<NonNullable<BlueprintCheck["blueprint"]>> }): BlueprintCheck {
  const errors = fields.errors ?? [];
  const version = fields.version ?? 1;
  return {
    valid: errors.length === 0,
    version,
    newer: version > 1,
    errors,
    ignored: fields.ignored ?? [],
    blueprint:
      errors.length > 0
        ? null
        : { version, env: [], mcp_tokens: [], previews: [], pulsars: [], memory_max: null, privileged: null, ...fields.blueprint },
  };
}

const NOTHING: DemoRepository["brings"] = { claude_md: null, hooks: [], plugins: [], marketplaces: [], mcp_servers: [], skills: [], errors: [] };

/** The repositories the demo starts with: those of its Protos (names), and installable, invalid and archived ones. */
export function seedRepositories(names: string[]): DemoRepository[] {
  return [
    ...names.map((name): DemoRepository => ({ name, description: null, archived: false, brings: NOTHING })),
    {
      name: "journal",
      description: "A notebook in Markdown, with search",
      archived: false,
      brings: {
        ...NOTHING,
        claude_md: { path: "CLAUDE.md", url: `${GITHUB}/journal/blob/${COMMIT}/CLAUDE.md` },
        hooks: [
          { file: ".claude/settings.json", event: "PostToolUse", matcher: "Edit|Write", type: "command", command: "npm run lint -- --fix" },
          { file: ".claude/settings.json", event: "SessionStart", matcher: null, type: "command", command: "./scripts/setup.sh" },
        ],
        plugins: [{ file: ".claude/settings.json", plugin: "tdd@mattpocock", enabled: true }],
        marketplaces: [
          { file: ".claude/settings.json", name: "mattpocock", repository: "mattpocock/skills", ref: null, source: { source: "github", repo: "mattpocock/skills" } },
        ],
        mcp_servers: [
          {
            name: "linear",
            config: { type: "http", url: "https://mcp.linear.app/mcp", headers: { Authorization: "Bearer ${NEBULA_MCP_LINEAR}" } },
            variables: ["NEBULA_MCP_LINEAR"],
            error: null,
          },
          { name: "sqlite", config: { type: "stdio", command: "npx", args: ["-y", "mcp-server-sqlite", "journal.db"] }, variables: [], error: null },
        ],
        skills: [{ name: "write-note", description: "Writes a note in the house style.", path: ".claude/skills/write-note", error: null }],
      },
      blueprint: blueprintCheck({
        blueprint: {
          env: [
            { name: "SEARCH_API_KEY", description: "A key of the search service, from its dashboard.", mode: "provide", default: null },
            { name: "SESSION_SECRET", description: null, mode: "generate", default: null },
            { name: "PORT", description: "The port the server listens on.", mode: "default", default: "4000" },
          ],
          mcp_tokens: [{ name: "NEBULA_MCP_LINEAR", description: "A personal key of Linear, to read the issues of the journal." }],
          previews: [
            { service: "web", port: 4000, subdomain: "journal" },
            // Taken by the Proto atlas: the review tells it, and asks for another.
            { service: "api", port: 4001, subdomain: "atlas" },
          ],
          memory_max: "2G",
          pulsars: [
            { name: "nightly-index", kind: "shell", schedule: "*-*-* 02:30:00", command: "npm run index -- --rebuild" },
            {
              name: "weekly-digest",
              kind: "claude",
              schedule: "Mon *-*-* 08:00:00",
              prompt: "Read the notes written this week and write a digest of them in digests/<date>.md:\n- the topics that came back,\n- the open questions,\n- three notes worth reading again.",
            },
          ],
          privileged: { reason: "its search indexes the notes in a container of its own, with Docker in Docker" },
        },
      }),
      services: ["web", "api", "search"],
    },
    {
      name: "kanban",
      description: "A kanban board for the family",
      archived: false,
      brings: NOTHING,
      fails: "session",
      blueprint: blueprintCheck({
        version: 2,
        ignored: [{ line: 2, key: "guests" }],
        blueprint: { env: [{ name: "BOARD_SECRET", description: null, mode: "generate", default: null }] },
      }),
    },
    {
      name: "recipes",
      description: null,
      archived: false,
      brings: { ...NOTHING, claude_md: { path: "CLAUDE.md", url: `${GITHUB}/recipes/blob/${COMMIT}/CLAUDE.md` } },
      blueprint: blueprintCheck({
        errors: [{ line: 7, key: "previews[0].service", message: "previews[0].service: no service api in the compose file of the Proto: it has web" }],
      }),
    },
    { name: "Old_Site", description: "The site of 2019", archived: false, brings: NOTHING },
    { name: "legacy-api", description: "Replaced by atlas", archived: true, brings: NOTHING },
    {
      name: "storefront",
      account: "acme-studio",
      description: "The shop of the studio",
      archived: false,
      brings: { ...NOTHING, claude_md: { path: "CLAUDE.md", url: `https://github.com/acme-studio/storefront/blob/${COMMIT}/CLAUDE.md` } },
      blueprint: blueprintCheck({
        blueprint: {
          env: [{ name: "SESSION_SECRET", description: null, mode: "generate", default: null }],
          previews: [
            { service: "web", port: 3000, subdomain: null },
            { service: "api", port: 3001, subdomain: null },
          ],
        },
      }),
      services: ["web", "api"],
      fails: "session",
    },
    // The name of a Proto of the demo: another is chosen on its review.
    { name: "atlas", account: "acme-studio", description: "The maps of the studio, not the Proto atlas", archived: false, brings: NOTHING },
    { name: "nebula-forge", account: "acme-studio", description: "The repository this Nebula is built from", archived: false, brings: NOTHING },
  ];
}

const NAME_PATTERN = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;
const RESERVED_NAMES = ["code", "nebula", "dash", "vpn", "admin", "nursery"];

const accountOf = (repository: DemoRepository) => repository.account ?? ORGANIZATION;
const fullName = (repository: DemoRepository) => `${accountOf(repository)}/${repository.name}`;

/** The Proto a repository is that of; null without one. */
function protoOf(state: DemoState, repository: DemoRepository): string | null {
  const name = repository.account ? repository.proto : repository.name;
  return name !== undefined && state.protos.some((proto) => proto.name === name) ? name : null;
}

/** Why no new Proto can have that name, as the real CLI tells it; null when it can. */
function protoError(state: DemoState, name: string): string | null {
  if (!NAME_PATTERN.test(name)) return `invalid name '${name}': use 1 to 63 lowercase letters, digits and dashes, starting and ending with a letter or a digit`;
  if (RESERVED_NAMES.includes(name)) return `'${name}' is reserved by Nebula: choose another name`;
  if (state.protos.some((proto) => proto.name === name)) return `a Proto named '${name}' already exists in /home/dev/protos`;
  return null;
}

/** Whether a repository can be installed, as the real CLI tells it. */
function installability(state: DemoState, repository: DemoRepository): [RepositoryStatus, string | null] {
  const { name, archived } = repository;
  if (repository.account) {
    const proto = protoOf(state, repository);
    if (name === "nebula-forge") return ["forbidden", "never a Proto: Nebula is built from it, and a session that writes in it could change the whole server (ADR 0035)"];
    if (proto) return ["proto", `it is the repository of the Proto ${proto}: a repository is that of a single Proto`];
    return archived ? ["archived", "it is archived: unarchive it on GitHub to install it"] : ["installable", null];
  }
  if (state.protos.some((proto) => proto.name === name)) return ["proto", `${name} is already a Proto: delete it before installing its repository again`];
  if (!NAME_PATTERN.test(name)) {
    return [
      "invalid",
      `invalid name '${name}': use 1 to 63 lowercase letters, digits and dashes, starting and ending with a letter or a digit. A Proto is named after its repository: rename the repository on GitHub`,
    ];
  }
  if (RESERVED_NAMES.includes(name)) return ["invalid", `'${name}' is reserved by Nebula: choose another name. A Proto is named after its repository: rename the repository on GitHub`];
  if (archived) return ["archived", "it is archived: unarchive it on GitHub to install it"];
  return ["installable", null];
}

/** Every repository of the demo, sorted by name: those of its Protos stay once they are deleted, as on GitHub. */
function allRepositories(state: DemoState): DemoRepository[] {
  return [...state.repositories].sort((a, b) => a.name.localeCompare(b.name) || accountOf(a).localeCompare(accountOf(b)));
}

/** The repository a new Proto of the demo gets, as nebula proto create makes it on GitHub. */
export function addProtoRepository(state: DemoState, name: string) {
  if (!state.repositories.some((repository) => !repository.account && repository.name === name)) state.repositories.push({ name, description: null, archived: false, brings: NOTHING });
}

function findRepository(state: DemoState, name: string, full: string | undefined): DemoRepository {
  const wanted = (full ?? `${ORGANIZATION}/${name}`).toLowerCase();
  const repository = allRepositories(state).find((candidate) => fullName(candidate).toLowerCase() === wanted);
  if (!repository && full && !wanted.startsWith(`${ORGANIZATION}/`)) throw new DemoError(`the GitHub App of ${full.split("/")[0]} reaches no repository ${full.split("/")[1]}: grant it on GitHub`);
  if (!repository) {
    throw new DemoError(`the GitHub App reaches no repository ${ORGANIZATION}/${name}: create it, or fork it into ${ORGANIZATION}, on GitHub; nebula never creates nor forks the repository of an installation`);
  }
  return repository;
}

/** nebula proto repositories --json: an account out of reach hides none of the others. */
export function listRepositories(state: DemoState): RepositoryList {
  const { connections } = listConnections(state);
  const errors: Record<string, string> = { suspended: "is suspended on GitHub", "pending-install": "is not installed on it", missing: "is not installed on it", "needs-key": "has no key here: the account must be reconnected" };
  const accounts = connections.map(({ id, account, kind, managed, manage_url, install_url, state: is, error: unread }): RepositoryAccount => {
    const why = is ? errors[is] : undefined;
    return { id, account, kind, managed, manage_url: manage_url ?? install_url, error: why ? `the GitHub App of ${account} ${why}` : unread };
  });
  const reached = new Map(accounts.filter((account) => !account.error).map((account) => [account.account, account.id]));
  return {
    organization: ORGANIZATION,
    connections: accounts,
    repositories: allRepositories(state).filter((repository) => reached.has(accountOf(repository))).map((repository, index) => {
      const [status, reason] = installability(state, repository);
      const proto = protoOf(state, repository);
      return {
        id: 1000 + index,
        name: repository.name,
        account: accountOf(repository),
        connection: reached.get(accountOf(repository))!,
        url: `https://github.com/${fullName(repository)}`,
        description: repository.description,
        private: true,
        archived: repository.archived,
        default_branch: "main",
        status,
        reason,
        proto,
        install: proto ? (state.installs[proto] ?? null) : null,
      };
    }),
  };
}

/** nebula proto install --plan --json. */
export function planInstall(state: DemoState, name: string, full: string | undefined): InstallPlan {
  const repository = findRepository(state, name, full);
  const [status, reason] = installability(state, repository);
  const installable = status === "installable";
  const url = `https://github.com/${fullName(repository)}`;
  return {
    proto: protoOf(state, repository) ?? name,
    proto_error: installable && repository.account ? protoError(state, name) : null,
    proto_choice: repository.account !== undefined,
    repository: fullName(repository),
    account: accountOf(repository),
    url,
    default_branch: "main",
    commit: installable ? COMMIT : null,
    status,
    reason,
    installable,
    steps: [...INSTALL_STEPS],
    selection: { mcp_servers: [], blueprint: true, env: {}, mcp_tokens: {}, memory_max: true, previews: true, pulsars: [] },
    ...(installable ? repository.brings : NOTHING),
    blueprint: installable && repository.blueprint ? { path: "nebula.blueprint.yml", url: `${url}/blob/${COMMIT}/nebula.blueprint.yml`, check: repository.blueprint } : null,
    mcp_tokens: installable ? planTokens(state, repository) : [],
    ...(installable ? planSettings(state, { ...repository, name }) : { previews: [], memory_max: null, memory_max_error: null }),
    domain: DEMO_DOMAIN,
  };
}

/** The subdomain each Preview of a Blueprint is suggested on: its own, else the name of the Proto, then <proto>-<service>. */
function suggestedSubdomains(name: string, previews: { service: string; subdomain: string | null }[]): Map<string, string> {
  return new Map(previews.map((preview, index) => [preview.service, preview.subdomain ?? (index === 0 ? name : `${name}-${preview.service}`)]));
}

/** Why the real CLI would refuse the subdomain of a Preview of the Proto installed; null when it is free. */
function subdomainError(state: DemoState, name: string, service: string, subdomain: string, chosen: Map<string, string>): string | null {
  if (!NAME_PATTERN.test(subdomain)) {
    return `invalid subdomain '${subdomain}': use 1 to 63 lowercase letters, digits and dashes, starting and ending with a letter or a digit`;
  }
  if (RESERVED_NAMES.includes(subdomain)) return `'${subdomain}' is reserved by Nebula: choose another subdomain`;
  const other = [...chosen].find(([each, taken]) => taken === subdomain && each !== service);
  if (other) return `'${subdomain}' is also the subdomain of the Preview of ${other[0]} in this installation`;
  for (const proto of state.protos) {
    if (proto.name === name) continue;
    if (proto.name === subdomain) return `'${subdomain}' is the name of the Proto ${subdomain}, kept for its first Preview`;
    const host = proto.previews.map((preview) => new URL(preview.url).hostname).find((each) => each.split(".")[0] === subdomain);
    if (host) return `'${subdomain}' is the subdomain of a Preview of ${proto.name}: ${host}`;
  }
  return null;
}

/** A size of memory in bytes, as the real CLI reads one: 512M, 4G, 4GiB, 1.5G; null otherwise. */
function memoryBytes(size: string): number | null {
  const match = /^(\d+(?:\.\d+)?)\s*([KMGT])?(?:i?B)?$/i.exec(size.trim());
  if (!match) return null;
  const units: Record<string, number> = { "": 1, K: 2 ** 10, M: 2 ** 20, G: 2 ** 30, T: 2 ** 40 };
  return Math.floor(Number(match[1]) * units[(match[2] ?? "").toUpperCase()]!);
}

/** Why the real CLI would refuse a ceiling of memory on the server of the demo; null otherwise. */
function memoryError(size: string): string | null {
  const bytes = memoryBytes(size);
  if (bytes === null) return `${size} is not a size of memory: give one such as 512M, 4G or 4GiB`;
  if (bytes < MIN_PROTO_MEMORY) return `${(bytes / 2 ** 20).toFixed(1)} MiB is too little for a Proto: its enclosure needs 512.0 MiB at least`;
  if (bytes > DEMO_MEMORY) return `${(bytes / 2 ** 30).toFixed(1)} GiB is more than the memory of the server, ${(DEMO_MEMORY / 2 ** 30).toFixed(1)} GiB`;
  return null;
}

/** The Previews and the ceiling of memory of a valid Blueprint, checked against the demo, as --plan gives them. */
function planSettings(state: DemoState, repository: DemoRepository): Pick<InstallPlan, "previews" | "memory_max" | "memory_max_error"> {
  const blueprint = repository.blueprint?.valid ? repository.blueprint.blueprint : null;
  if (!blueprint) return { previews: [], memory_max: null, memory_max_error: null };
  const chosen = suggestedSubdomains(repository.name, blueprint.previews);
  const previews: PlanPreview[] = blueprint.previews.map((preview) => {
    const subdomain = chosen.get(preview.service)!;
    return { service: preview.service, port: preview.port, subdomain, after_proto: preview.subdomain === null, subdomain_error: subdomainError(state, repository.name, preview.service, subdomain, chosen) };
  });
  return { previews, memory_max: blueprint.memory_max, memory_max_error: blueprint.memory_max ? memoryError(blueprint.memory_max) : null };
}

/** The subdomains and the ceiling the selection gives, checked as nebula proto install --check does. */
function selectionErrors(state: DemoState, name: string, selection: InstallSelection): Omit<SelectionCheck, "proto" | "proto_error"> {
  const listed = Array.isArray(selection.previews) ? selection.previews : [];
  const chosen = new Map(listed.filter((preview) => preview.subdomain).map((preview) => [preview.service, preview.subdomain!]));
  return {
    previews: [...chosen].map(([service, subdomain]) => ({ service, subdomain, subdomain_error: subdomainError(state, name, service, subdomain, chosen) })),
    memory_max_error: typeof selection.memory_max === "string" ? memoryError(selection.memory_max) : null,
  };
}

/** nebula proto install --check --json. */
export function checkInstall(state: DemoState, name: string, input: string): SelectionCheck {
  const selection: InstallSelection = { ...DEFAULT_SELECTION, ...readSelection(input) };
  return { proto: name, proto_error: protoError(state, name), ...selectionErrors(state, name, selection) };
}

const DEFAULT_SELECTION: InstallSelection = { mcp_servers: [], blueprint: true, env: {}, mcp_tokens: {}, memory_max: true, previews: true, pulsars: [] };

/** The tokens its MCP servers reference, then those its Blueprint declares alone, as the real CLI lists them. */
function planTokens(state: DemoState, repository: DemoRepository): PlanToken[] {
  const declared = repository.blueprint?.blueprint?.mcp_tokens ?? [];
  const servers = new Map<string, string[]>();
  for (const server of repository.brings.mcp_servers) {
    for (const variable of server.variables) if (TOKEN_NAME.test(variable)) servers.set(variable, [...(servers.get(variable) ?? []), server.name]);
  }
  const names = [...servers.keys(), ...declared.map((token) => token.name).filter((name) => !servers.has(name))];
  return names.map((name) => ({
    name,
    description: declared.find((token) => token.name === name)?.description ?? null,
    servers: servers.get(name) ?? [],
    global: name in (state.tokens[""] ?? {}),
  }));
}

/** The selection read on stdin, checked as the real CLI checks it: never a value in a refusal. */
function readSelection(input: string): Partial<InstallSelection> {
  if (!input.trim()) return {};
  let given: unknown;
  try {
    given = JSON.parse(input);
  } catch (error) {
    throw new DemoError(`the selection read on stdin is no JSON: ${(error as Error).message}`);
  }
  if (typeof given !== "object" || given === null || Array.isArray(given)) throw new DemoError("the selection read on stdin must be a JSON object: see nebula proto install --help");
  const keys = ["mcp_servers", "blueprint", "env", "mcp_tokens", "memory_max", "previews", "pulsars"];
  const unknown = Object.keys(given).find((key) => !keys.includes(key));
  if (unknown) throw new DemoError(`unknown key ${unknown} in the selection: it takes ${keys.join(", ")}`);
  const { mcp_servers: servers, blueprint, env, mcp_tokens: tokens, memory_max: memory, previews, pulsars } = given as Record<string, unknown>;
  if (memory !== undefined && typeof memory !== "boolean" && !(typeof memory === "string" && memory.trim())) {
    throw new DemoError("memory_max of the selection must be true (the ceiling the Blueprint suggests), false (the default ceiling of Nebula) or a size such as 4G");
  }
  if (previews !== undefined && previews !== true) {
    const valid =
      Array.isArray(previews) &&
      previews.every(
        (preview: unknown) =>
          typeof preview === "object" &&
          preview !== null &&
          typeof (preview as SelectedPreview).service === "string" &&
          ((preview as SelectedPreview).subdomain == null || typeof (preview as SelectedPreview).subdomain === "string"),
      );
    if (!valid) throw new DemoError("previews of the selection must be true (every Preview of the Blueprint) or a JSON array of the Previews to expose, each with its service and its subdomain");
  }
  if (servers !== undefined && !(Array.isArray(servers) && servers.every((server) => typeof server === "string"))) {
    throw new DemoError("mcp_servers of the selection must be a JSON array of names of MCP servers");
  }
  if (pulsars !== undefined && !(Array.isArray(pulsars) && pulsars.every((pulsar) => typeof pulsar === "string" && NAME_PATTERN.test(pulsar)))) {
    throw new DemoError("pulsars of the selection must be a JSON array of names of Pulsars: those to enable");
  }
  if (blueprint !== undefined && typeof blueprint !== "boolean") throw new DemoError("blueprint of the selection must be true (installed with its Blueprint) or false (bare)");
  if (env !== undefined) {
    if (typeof env !== "object" || env === null || Array.isArray(env)) throw new DemoError("env of the selection must be a JSON object: the value of each variable by its name");
    for (const [name, value] of Object.entries(env)) {
      if (!ENV_NAME.test(name)) throw new DemoError(`invalid name of variable '${name}': letters, digits and _, not starting with a digit`);
      if (typeof value !== "string") throw new DemoError(`the value of the variable ${name} must be a string`);
      if (!isEnvValue(value)) throw new DemoError(`the value of the variable ${name} holds a line break: a value of the .env is one line`);
    }
  }
  if (tokens !== undefined) {
    if (typeof tokens !== "object" || tokens === null || Array.isArray(tokens)) throw new DemoError("mcp_tokens of the selection must be a JSON object: the value of each token by its name");
    for (const [name, value] of Object.entries(tokens)) {
      if (!TOKEN_NAME.test(name)) throw new DemoError(`invalid token name '${name}': a token of Nebula is named NEBULA_MCP_…, in capitals, digits and _`);
      if (typeof value !== "string" || value === "") throw new DemoError(`the value of the token ${name} must be a string, not empty`);
    }
  }
  return given as Partial<InstallSelection>;
}

const MESSAGES: Record<Exclude<InstallStepName, "env" | "mcp-tokens" | "memory-limit" | "compose" | "previews" | "pulsars" | "privileged">, (name: string, repository: string) => string> = {
  clone: (name, repository) => `Cloned ${repository} into /home/dev/protos/${name}`,
  folder: (name) => `Gave /home/dev/protos/${name} to the containers`,
  trust: (name) => `Trusted /home/dev/protos/${name} for Claude (ADR 0012)`,
  "mcp-servers": () => "Approved the MCP servers ticked",
  session: (name) => `Started its Claude session: '${name}' in the Claude app`,
};

const REQUIRES: Record<InstallStepName, InstallStepName[]> = {
  clone: [],
  folder: ["clone"],
  trust: ["clone"],
  env: ["folder"],
  "mcp-tokens": ["clone"],
  "mcp-servers": ["folder"],
  session: ["folder", "trust", "env", "mcp-tokens", "mcp-servers"],
  "memory-limit": ["env"],
  compose: ["env", "memory-limit"],
  previews: ["compose"],
  pulsars: ["folder", "env"],
  privileged: ["clone", "env"],
};

/** What an installation asks of the demo CLI, as the real one calls nebula proto create, limit and expose. */
export interface InstallActions {
  create(name: string, repository: string): void;
  limit(name: string, bytes: number): void;
  expose(name: string, service: string, subdomain: string, port: number): void;
}

/** The Blueprint the steps after the session read: null when installed bare or without one. */
function installedBlueprint(repository: DemoRepository, selection: InstallSelection) {
  if (!selection.blueprint || !repository.blueprint) return null;
  if (!repository.blueprint.valid || !repository.blueprint.blueprint) {
    const first = repository.blueprint.errors[0]!;
    throw new DemoError(
      `the Blueprint of ${repository.name} is invalid (${first.line ? `line ${first.line}: ` : ""}${first.message}): fix it on GitHub and install the repository again, or install the Proto without its Blueprint: run this step again with {"blueprint": false} on stdin`,
    );
  }
  return repository.blueprint.blueprint;
}

const withoutBlueprint = (selection: InstallSelection) => (selection.blueprint ? "No Blueprint" : "Installed without its Blueprint");

/** The step memory-limit, as the real CLI runs it: the ceiling of the Blueprint, the one given, or the default one. */
function installMemory(repository: DemoRepository, selection: InstallSelection, actions: InstallActions): string {
  if (selection.memory_max === false) return "Refused the ceiling of memory of its Blueprint: the default ceiling of Nebula";
  let size: string;
  let origin: string;
  if (selection.memory_max === true) {
    const blueprint = installedBlueprint(repository, selection);
    if (!blueprint) return `${withoutBlueprint(selection)}: the default ceiling of memory of Nebula`;
    if (!blueprint.memory_max) return "Its Blueprint suggests no ceiling of memory: the default ceiling of Nebula";
    [size, origin] = [blueprint.memory_max, "as its Blueprint suggests"];
  } else {
    [size, origin] = [selection.memory_max, "as the selection gives it"];
  }
  const refused = memoryError(size);
  if (refused) throw new DemoError(refused);
  actions.limit(repository.name, memoryBytes(size)!);
  return `Set its ceiling of memory to ${size}, ${origin}`;
}

/** The step compose, as the real CLI runs it through the warden: the services of the repository started. */
function installCompose(state: DemoState, repository: DemoRepository, selection: InstallSelection): string {
  const name = repository.name;
  if (!installedBlueprint(repository, selection)) return `${withoutBlueprint(selection)}: its compose file is left stopped, to start from the Observatory`;
  if (!repository.services?.length) return "No compose file: nothing to start";
  const proto = state.protos.find((candidate) => candidate.name === name)!;
  proto.services = repository.services.map((service) => ({ name: service, state: "running", health: null }));
  proto.status = "running";
  return `Started the compose file of ${name} through the warden`;
}

/** The step previews, as the real CLI runs it: each Preview ticked exposed, one refused failing the step. */
function installPreviews(state: DemoState, repository: DemoRepository, selection: InstallSelection, actions: InstallActions): string {
  const name = repository.name;
  const blueprint = installedBlueprint(repository, selection);
  const declared = blueprint?.previews ?? [];
  if (declared.length === 0) {
    if (selection.previews !== true && selection.previews.length) throw new DemoError(`${name} declares no Preview in a Blueprint: give none in previews of the selection`);
    return blueprint ? "Its Blueprint declares no Preview: none exposed" : `${withoutBlueprint(selection)}: no Preview exposed`;
  }
  const suggested = suggestedSubdomains(name, declared);
  const chosen = selection.previews === true ? [...suggested.keys()].map((service) => ({ service, subdomain: null })) : selection.previews;
  const unknown = chosen.find((preview) => !suggested.has(preview.service));
  if (unknown) throw new DemoError(`the Blueprint of ${name} declares no Preview of ${unknown.service}: tick only those it declares`);
  if (chosen.length === 0) return "No Preview ticked: none exposed";
  const exposed: string[] = [];
  const failed: string[] = [];
  for (const preview of chosen) {
    const subdomain = preview.subdomain || suggested.get(preview.service)!;
    const port = declared.find((each) => each.service === preview.service)!.port ?? 80;
    const refused = subdomainError(state, name, preview.service, subdomain, new Map([[preview.service, subdomain]]));
    try {
      if (refused) throw new DemoError(refused);
      actions.expose(name, preview.service, subdomain, port);
      exposed.push(`${preview.service} on https://${subdomain}.${DEMO_DOMAIN}`);
    } catch (error) {
      if (!(error instanceof DemoError)) throw error;
      failed.push(`${preview.service} on ${subdomain}: ${error.message}`);
    }
  }
  if (failed.length) {
    throw new DemoError(
      `could not expose ${failed.join("; ")}${exposed.length ? ` (exposed: ${exposed.join(", ")})` : ""}: fix the cause, or give another subdomain in previews of the selection, then run this step again`,
    );
  }
  return `Exposed ${exposed.join(", ")}`;
}

const NEVER_SAVED = "values are never saved with the installation: give them again on stdin to run this step again";
const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";

/** The step env, as the real CLI runs it: the variables of the Blueprint written in the .env of the Proto. */
function installEnv(state: DemoState, repository: DemoRepository, selection: InstallSelection, now: number): string {
  const name = repository.name;
  if (!selection.blueprint) return "Installed without its Blueprint: no variable written";
  const check = repository.blueprint;
  if (!check) {
    if (Object.keys(selection.env).length) throw new DemoError(`${name} has no Blueprint: it declares no variable, give none in env of the selection`);
    return "No Blueprint: no variable written";
  }
  if (!check.valid || !check.blueprint) {
    const first = check.errors[0]!;
    throw new DemoError(
      `the Blueprint of ${name} is invalid (${first.line ? `line ${first.line}: ` : ""}${first.message}): fix it on GitHub and install the repository again, or install the Proto without its Blueprint: run this step again with {"blueprint": false} on stdin`,
    );
  }
  const declared = check.blueprint.env;
  const unknown = Object.keys(selection.env).find((variable) => !declared.some((each) => each.name === variable));
  if (unknown) throw new DemoError(`the Blueprint of ${name} declares no variable ${unknown}: give only those it declares`);
  const missing = declared.filter((variable) => variable.mode === "provide" && !(variable.name in selection.env)).map((variable) => variable.name);
  if (missing.length) throw new DemoError(`the Blueprint of ${name} asks for the value of ${missing.join(", ")}: give it in env of the selection; ${NEVER_SAVED}`);
  if (declared.length === 0) return "Its Blueprint declares no variable: none written";
  const written: string[] = [];
  const variables: [string, string][] = declared.map((variable) => {
    const given = selection.env[variable.name];
    const origin = given !== undefined ? "given" : variable.mode === "default" ? "default" : "generated";
    written.push(`${variable.name} (${origin})`);
    const value = given ?? (variable.mode === "default" ? variable.default! : Array.from({ length: 32 }, () => ALPHABET[randomInt(ALPHABET.length)]).join(""));
    return [variable.name, value];
  });
  state.env[name] = { variables, changed: now, restartNeeded: false };
  if (!state.blueprints) state.blueprints = {};
  state.blueprints[name] = check.blueprint;
  return `Wrote ${written.length} variables in /home/dev/protos/${name}/.env, kept out of git: ${written.join(", ")}`;
}

/** The step mcp-tokens, as the real CLI runs it: the tokens of the selection, the Proto's alone. */
function installTokens(state: DemoState, repository: DemoRepository, selection: InstallSelection): string {
  const name = repository.name;
  const referenced = new Set(repository.brings.mcp_servers.flatMap((server) => server.variables.filter((variable) => TOKEN_NAME.test(variable))));
  const unknown = Object.keys(selection.mcp_tokens).find((token) => !referenced.has(token));
  if (unknown) throw new DemoError(`no MCP server of the .mcp.json of ${name} references the token ${unknown}: give only the tokens its servers reference`);
  const given = Object.keys(selection.mcp_tokens).sort();
  if (given.length) state.tokens[name] = { ...state.tokens[name], ...selection.mcp_tokens };
  const kept = { ...state.tokens[""], ...state.tokens[name] };
  const missing = [...referenced].filter((token) => !(token in kept)).sort();
  const done = given.length ? `Kept the MCP tokens ${given.join(", ")} for ${name} alone` : "No MCP token given";
  return missing.length ? `${done}; missing: ${missing.join(", ")}, to set in the Configurations of ${name}, where their servers show them missing` : done;
}

/** The step pulsars, as the real CLI runs it: the Pulsars of the Blueprint, paused unless ticked. */
function installPulsars(state: DemoState, repository: DemoRepository, selection: InstallSelection): string {
  const name = repository.name;
  const blueprint = installedBlueprint(repository, selection);
  const declared = blueprint?.pulsars ?? [];
  const unknown = selection.pulsars.find((pulsar) => !declared.some((each) => each.name === pulsar));
  if (unknown) throw new DemoError(`the Blueprint of ${name} declares no Pulsar ${unknown}: tick only those it declares`);
  if (declared.length === 0) return blueprint ? "No Pulsar in its Blueprint: none created" : "No Blueprint: no Pulsar created";
  const done = declared.map((pulsar) => {
    if (state.pulsars.some((each) => each.proto === name && each.name === pulsar.name)) return `${pulsar.name} (kept)`;
    const enabled = selection.pulsars.includes(pulsar.name);
    state.pulsars.push(
      pulsar.kind === "shell"
        ? { proto: name, name: pulsar.name, kind: "shell", command: pulsar.command, schedule: pulsar.schedule, modify: false, timeout: 30, enabled }
        : { proto: name, name: pulsar.name, kind: "claude", prompt: pulsar.prompt, schedule: pulsar.schedule, modify: false, timeout: 30, max_turns: 50, model: "default", enabled },
    );
    return `${pulsar.name} (${enabled ? "enabled" : "paused"})`;
  });
  return `Created the Pulsars ${done.join(", ")}`;
}

/** The step privileged, as the real CLI runs it: a request with the reason of the Blueprint, never granted. */
function installPrivileged(state: DemoState, repository: DemoRepository, selection: InstallSelection, now: number): string {
  const name = repository.name;
  const blueprint = installedBlueprint(repository, selection);
  if (!blueprint?.privileged) return blueprint ? "Its Blueprint asks for no Privileged Proto" : "No Blueprint: nothing asked";
  const proto = state.protos.find((candidate) => candidate.name === name)!;
  if (proto.privileged) return `${name} is a Privileged Proto already: nothing asked`;
  if (proto.privileged_request?.reason === blueprint.privileged.reason) return `A request to make ${name} a Privileged Proto waits already for the owner, in the Observatory`;
  proto.privileged_request = { reason: blueprint.privileged.reason, origin: "blueprint", at: new Date(now).toISOString().replace(/\.\d{3}Z$/, "Z") };
  return `Asked for ${name} to become a Privileged Proto: the request waits for the owner, who approves or refuses it in the Observatory, with the password`;
}

/**
 * nebula proto install --accept, or --retry of a step: creates the Proto (create), then runs the steps; the one the
 * repository names fails the first time. Gives the result, which the demo CLI prints, with the exit status 7 when a step
 * failed.
 */
export function install(state: DemoState, name: string, full: string | undefined, retry: string | undefined, input: string, now: number, actions: InstallActions): InstallResult {
  const selection: InstallSelection = { ...DEFAULT_SELECTION, ...readSelection(input) };
  // A subdomain or a ceiling the CLI would refuse: refused before any step, as the real one does.
  const errors = selectionErrors(state, name, selection);
  const refusedPreview = errors.previews.find((preview) => preview.subdomain_error);
  if (refusedPreview) throw new DemoError(`the Preview of ${refusedPreview.service}: ${refusedPreview.subdomain_error}: give it another subdomain in previews of the selection`);
  if (errors.memory_max_error) throw new DemoError(`memory_max of the selection: ${errors.memory_max_error}`);
  let result: InstallResult;
  let chosen: Set<string>;
  let before: InstallResult["steps"] | null = null;
  const found = findRepository(state, name, retry === undefined ? full : state.installs[name]?.repository);
  // Its steps name the Proto, whose name is that of its repository but in a connected account.
  const repository = { ...found, name };
  if (retry === undefined) {
    const [status, reason] = installability(state, found);
    if (status !== "installable") throw new DemoError(`cannot install ${fullName(found)}: ${reason}`);
    const refused = found.account ? protoError(state, name) : found.name === name ? null : `in ${ORGANIZATION}, a Proto is named after its repository: ${found.name}`;
    if (refused) throw new DemoError(`cannot install ${fullName(found)} as ${name}: ${refused}`);
    const servers = repository.brings.mcp_servers.map((server) => server.name);
    const missing = (selection.mcp_servers ?? []).find((server) => !servers.includes(server));
    if (missing) throw new DemoError(`no MCP server ${missing} in the .mcp.json of ${name}`);
    actions.create(name, fullName(found));
    if (found.account) found.proto = name;
    result = {
      proto: name,
      repository: fullName(found),
      commit: COMMIT,
      complete: false,
      steps: INSTALL_STEPS.map((step) => ({ name: step, status: "pending", message: null, error: null })),
    };
    chosen = new Set(INSTALL_STEPS);
  } else {
    const saved = state.installs[name];
    if (!saved || !state.protos.some((proto) => proto.name === name)) throw new DemoError(`no installation of ${name} to take up: install it again, without --retry`);
    if (saved.steps.find((step) => step.name === retry)?.status === "done") {
      throw new DemoError(`the step ${retry} of the installation of ${name} is done: nothing to run again`);
    }
    // A step added since: it waits as the others.
    saved.steps = INSTALL_STEPS.map((step) => saved.steps.find((each) => each.name === step) ?? { name: step, status: "pending", message: null, error: null });
    before = structuredClone(saved.steps);
    result = saved;
    chosen = new Set([retry, ...saved.steps.filter((step) => step.status === "pending" || step.status === "skipped").map((step) => step.name)]);
  }
  const status = (step: InstallStepName) => result.steps.find((each) => each.name === step)!.status;
  for (const step of result.steps) {
    if (!chosen.has(step.name)) continue;
    const waiting = REQUIRES[step.name].find((required) => status(required) !== "done");
    if (waiting) {
      Object.assign(step, { status: "skipped", message: null, error: `waits for the step ${waiting}` });
    } else if (repository.fails === step.name && retry === undefined) {
      Object.assign(step, { status: "failed", message: null, error: `could not start the Claude session of ${name}: Job for claude-rc@${name}.service failed` });
    } else {
      try {
        let message: string;
        if (step.name === "env") message = installEnv(state, repository, selection, now);
        else if (step.name === "mcp-tokens") message = installTokens(state, repository, selection);
        else if (step.name === "memory-limit") message = installMemory(repository, selection, actions);
        else if (step.name === "compose") message = installCompose(state, repository, selection);
        else if (step.name === "previews") message = installPreviews(state, repository, selection, actions);
        else if (step.name === "pulsars") message = installPulsars(state, repository, selection);
        else if (step.name === "privileged") message = installPrivileged(state, repository, selection, now);
        else message = MESSAGES[step.name](name, fullName(found));
        if (step.name === "clone" && repository.brings.mcp_servers.length) {
          state.mcp[name] = Object.fromEntries(repository.brings.mcp_servers.map((server) => [server.name, server.config]));
        }
        Object.assign(step, { status: "done", message, error: null });
      } catch (error) {
        if (!(error instanceof DemoError)) throw error;
        Object.assign(step, { status: "failed", message: null, error: error.message });
      }
    }
  }
  result.complete = result.steps.every((step) => step.status === "done");
  const proto = state.protos.find((candidate) => candidate.name === name);
  if (proto) proto.session = status("session") === "done" ? "active" : "inactive";
  state.installs[name] = result;
  state.installing = { ...state.installing, [name]: { at: now, before } };
  return result;
}

/**
 * How long each step of an installation of the demo seems to take: the demo CLI waits as long for each step its
 * installation ran before it prints the result, and --progress shows them end one after the other meanwhile. None when
 * the actions of the demo take no time (NEBULA_DEMO_DELAY_MS=0, the tests), unless NEBULA_DEMO_STEP_MS says otherwise.
 */
export function demoStepMs(): number {
  if (process.env.NEBULA_DEMO_STEP_MS !== undefined) return Number(process.env.NEBULA_DEMO_STEP_MS);
  return process.env.NEBULA_DEMO_DELAY_MS === "0" ? 0 : 450;
}

/** The indexes of the steps the last installation of a Proto changed, in their order: those it ran. */
function ranSteps(result: InstallResult, before: InstallResult["steps"] | null): number[] {
  return result.steps.flatMap((step, index) => {
    const was = before?.[index];
    return !was || was.status !== step.status || was.message !== step.message || was.error !== step.error ? [index] : [];
  });
}

/** How long the demo CLI waits after an installation of that Proto, so that --progress shows its steps end one by one. */
export function installDuration(state: DemoState, name: string, stepMs: number): number {
  const result = state.installs[name];
  const running = state.installing?.[name];
  return result && running ? ranSteps(result, running.before).length * stepMs : 0;
}

/**
 * nebula proto install --progress --json of the demo: the installation as saved, its steps ending one after the other
 * from the moment it ran, each stepMs; those not reached yet as they were before it (pending for a new one).
 */
export function installProgress(state: DemoState, name: string, now: number, stepMs: number): InstallResult | null {
  const result = state.installs[name];
  if (!result || !state.protos.some((proto) => proto.name === name)) return null;
  const running = state.installing?.[name];
  if (!running || stepMs <= 0) return result;
  const ran = ranSteps(result, running.before);
  const reached = Math.floor((now - running.at) / stepMs);
  if (reached >= ran.length) return result;
  const hidden = new Set(ran.slice(Math.max(reached, 0)));
  const steps = result.steps.map((step, index) =>
    hidden.has(index) ? (running.before?.[index] ?? { name: step.name, status: "pending" as const, message: null, error: null }) : step,
  );
  return { ...result, complete: false, steps };
}
