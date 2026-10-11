import { INSTALL_STEPS, type InstallPlan, type InstallResult, type InstallStepName, type Repository, type RepositoryStatus } from "../shared/repositories.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The repositories of the organization of the Protos in the demo, as nebula proto repositories lists them, and what each
// brings to its installation, as nebula proto install --plan reads it (spec #174). An installation creates the Proto and
// runs its steps; the step a repository names fails once, to show a step run again.

const ORGANIZATION = "nebula-protos";
const GITHUB = `https://github.com/${ORGANIZATION}`;
const COMMIT = "9b1e4f7a2c6d8e0f1a3b5c7d9e2f4a6b8c0d1e3f";

/** A repository of the demo: what GitHub says of it, what it brings, and the step its installation fails once. */
export interface DemoRepository {
  name: string;
  description: string | null;
  archived: boolean;
  brings: Pick<InstallPlan, "claude_md" | "hooks" | "plugins" | "marketplaces" | "mcp_servers" | "skills" | "errors">;
  /** The step that fails the first time it runs; absent for none. */
  fails?: InstallStepName;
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
          { name: "linear", config: { type: "http", url: "https://mcp.linear.app/mcp" }, variables: [], error: null },
          { name: "sqlite", config: { type: "stdio", command: "npx", args: ["-y", "mcp-server-sqlite", "journal.db"] }, variables: [], error: null },
        ],
        skills: [{ name: "write-note", description: "Writes a note in the house style.", path: ".claude/skills/write-note", error: null }],
      },
    },
    { name: "kanban", description: "A kanban board for the family", archived: false, brings: NOTHING, fails: "session" },
    { name: "recipes", description: null, archived: false, brings: { ...NOTHING, claude_md: { path: "CLAUDE.md", url: `${GITHUB}/recipes/blob/${COMMIT}/CLAUDE.md` } } },
    { name: "Old_Site", description: "The site of 2019", archived: false, brings: NOTHING },
    { name: "legacy-api", description: "Replaced by atlas", archived: true, brings: NOTHING },
  ];
}

const NAME_PATTERN = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;
const RESERVED_NAMES = ["code", "nebula", "dash", "vpn", "admin", "nursery"];

/** Whether a repository can be installed, as the real CLI tells it. */
function installability(state: DemoState, name: string, archived: boolean): [RepositoryStatus, string | null] {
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
  return [...state.repositories].sort((a, b) => a.name.localeCompare(b.name));
}

/** The repository a new Proto of the demo gets, as nebula proto create makes it on GitHub. */
export function addProtoRepository(state: DemoState, name: string) {
  if (!state.repositories.some((repository) => repository.name === name)) state.repositories.push({ name, description: null, archived: false, brings: NOTHING });
}

function findRepository(state: DemoState, name: string): DemoRepository {
  const repository = allRepositories(state).find((candidate) => candidate.name === name);
  if (!repository) {
    throw new DemoError(`the GitHub App reaches no repository ${ORGANIZATION}/${name}: create it, or fork it into ${ORGANIZATION}, on GitHub; nebula never creates nor forks the repository of an installation`);
  }
  return repository;
}

/** nebula proto repositories --json. */
export function listRepositories(state: DemoState): { organization: string; repositories: Repository[] } {
  return {
    organization: ORGANIZATION,
    repositories: allRepositories(state).map((repository) => {
      const [status, reason] = installability(state, repository.name, repository.archived);
      return {
        name: repository.name,
        url: `${GITHUB}/${repository.name}`,
        description: repository.description,
        private: true,
        archived: repository.archived,
        default_branch: "main",
        status,
        reason,
        install: status === "proto" ? (state.installs[repository.name] ?? null) : null,
      };
    }),
  };
}

/** nebula proto install --plan --json. */
export function planInstall(state: DemoState, name: string): InstallPlan {
  const repository = findRepository(state, name);
  const [status, reason] = installability(state, name, repository.archived);
  const installable = status === "installable";
  return {
    proto: name,
    repository: `${ORGANIZATION}/${name}`,
    url: `${GITHUB}/${name}`,
    default_branch: "main",
    commit: installable ? COMMIT : null,
    status,
    reason,
    installable,
    steps: [...INSTALL_STEPS],
    selection: { mcp_servers: [] },
    ...(installable ? repository.brings : NOTHING),
  };
}

/** The selection read on stdin, checked as the real CLI checks it. */
function readSelection(input: string): { mcp_servers?: string[] } {
  if (!input.trim()) return {};
  let given: unknown;
  try {
    given = JSON.parse(input);
  } catch (error) {
    throw new DemoError(`the selection read on stdin is no JSON: ${(error as Error).message}`);
  }
  if (typeof given !== "object" || given === null || Array.isArray(given)) throw new DemoError("the selection read on stdin must be a JSON object: see nebula proto install --help");
  const unknown = Object.keys(given).find((key) => key !== "mcp_servers");
  if (unknown) throw new DemoError(`unknown key ${unknown} in the selection: it takes mcp_servers`);
  const servers = (given as { mcp_servers?: unknown }).mcp_servers;
  if (servers !== undefined && !(Array.isArray(servers) && servers.every((server) => typeof server === "string"))) {
    throw new DemoError("mcp_servers of the selection must be a JSON array of names of MCP servers");
  }
  return servers === undefined ? {} : { mcp_servers: servers as string[] };
}

const MESSAGES: Record<InstallStepName, (name: string) => string> = {
  clone: (name) => `Cloned ${ORGANIZATION}/${name} into /home/dev/protos/${name}`,
  folder: (name) => `Gave /home/dev/protos/${name} to the containers`,
  trust: (name) => `Trusted /home/dev/protos/${name} for Claude (ADR 0012)`,
  "mcp-servers": () => "Approved the MCP servers ticked",
  session: (name) => `Started its Claude session: '${name}' in the Claude app`,
};

const REQUIRES: Record<InstallStepName, InstallStepName[]> = {
  clone: [],
  folder: ["clone"],
  trust: ["clone"],
  "mcp-servers": ["folder"],
  session: ["folder", "trust", "mcp-servers"],
};

/**
 * nebula proto install --accept, or --retry of a step: creates the Proto (create), then runs the steps; the one the
 * repository names fails the first time. Gives the result, which the demo CLI prints, with the exit status 7 when a step
 * failed.
 */
export function install(state: DemoState, name: string, retry: string | undefined, input: string, create: (name: string) => void): InstallResult {
  const selection = readSelection(input);
  let result: InstallResult;
  let chosen: Set<string>;
  const repository = findRepository(state, name);
  if (retry === undefined) {
    const [status, reason] = installability(state, name, repository.archived);
    if (status !== "installable") throw new DemoError(`cannot install ${ORGANIZATION}/${name}: ${reason}`);
    const servers = repository.brings.mcp_servers.map((server) => server.name);
    const missing = (selection.mcp_servers ?? []).find((server) => !servers.includes(server));
    if (missing) throw new DemoError(`no MCP server ${missing} in the .mcp.json of ${name}`);
    create(name);
    result = {
      proto: name,
      repository: `${ORGANIZATION}/${name}`,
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
      Object.assign(step, { status: "done", message: MESSAGES[step.name](name), error: null });
    }
  }
  result.complete = result.steps.every((step) => step.status === "done");
  const proto = state.protos.find((candidate) => candidate.name === name);
  if (proto) proto.session = status("session") === "done" ? "active" : "inactive";
  state.installs[name] = result;
  return result;
}
