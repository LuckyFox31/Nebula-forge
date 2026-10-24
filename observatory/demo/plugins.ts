import type { PluginConfig, PluginVerb } from "../shared/plugins.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The marketplaces and plugins of the demo, as nebula config plugin shows and changes them through claude
// plugin: global or of a Proto, with the same refusals, and the Skills of a plugin also copied as Skills.

/** A plugin a marketplace of the demo offers. */
interface CatalogPlugin {
  description: string;
  version: string;
  skills: string[];
}

/** The marketplaces the demo can clone, offline, by repository of GitHub. */
const CATALOG: Record<string, { name: string; plugins: Record<string, CatalogPlugin> }> = {
  "mattpocock/skills": {
    name: "mattpocock",
    plugins: {
      "mattpocock-skills": {
        description: "Matt Pocock's agent skills for real engineering: grilling, TDD, code review and more.",
        version: "1.3.1",
        skills: ["code-review", "grilling", "prototype", "tdd", "to-spec", "to-tickets"],
      },
    },
  },
  "anthropics/claude-plugins-official": {
    name: "claude-plugins-official",
    plugins: {
      "commit-commands": { description: "Commands to commit, push and open pull requests.", version: "1.0.0", skills: [] },
      "frontend-design": { description: "Distinctive, production-grade interfaces.", version: "1.0.0", skills: ["frontend-design"] },
      "pr-review-toolkit": { description: "Agents that review a pull request from several angles.", version: "1.2.0", skills: [] },
      // Enough plugins for the search and the pages of the available ones.
      "agent-sdk-dev": { description: "Build and verify applications with the Claude Agent SDK.", version: "1.0.0", skills: [] },
      "code-review": { description: "Review the changes of a branch with several agents.", version: "1.0.0", skills: [] },
      "code-simplifier": { description: "Simplify recently changed code without changing what it does.", version: "1.0.0", skills: [] },
      "explanatory-output-style": { description: "Claude explains its choices as it works.", version: "1.0.0", skills: [] },
      "feature-dev": { description: "A guided workflow to explore, design and build a feature.", version: "1.0.0", skills: [] },
      "gopls-lsp": { description: "Go language server for code intelligence.", version: "1.0.0", skills: [] },
      hookify: { description: "Turn a correction into a hook that prevents it next time.", version: "0.9.0", skills: [] },
      "learning-output-style": { description: "Claude asks you to write the meaningful parts yourself.", version: "1.0.0", skills: [] },
      playground: { description: "Interactive HTML playgrounds to explore an idea.", version: "1.0.0", skills: [] },
      "plugin-dev": { description: "Create and validate plugins, their commands, agents and hooks.", version: "1.1.0", skills: [] },
      "pyright-lsp": { description: "Python language server for types and references.", version: "1.0.0", skills: [] },
      "ralph-loop": { description: "Run the same prompt in a loop until the work is done.", version: "1.0.0", skills: [] },
      "rust-analyzer-lsp": { description: "Rust language server for code intelligence.", version: "1.0.0", skills: [] },
      "security-guidance": { description: "Warns about security issues while editing files.", version: "1.0.0", skills: [] },
      "typescript-lsp": { description: "TypeScript language server for types and references.", version: "1.0.0", skills: [] },
      context7: { description: "Up-to-date documentation of libraries, by MCP.", version: "1.0.0", skills: [] },
      github: { description: "Issues, pull requests and repositories of GitHub, by MCP.", version: "1.0.0", skills: [] },
      linear: { description: "Issues and projects of Linear, by MCP.", version: "1.0.0", skills: [] },
      playwright: { description: "Drive a browser to check a page, by MCP.", version: "1.0.0", skills: [] },
      sentry: { description: "Errors and performance of Sentry, by MCP.", version: "1.0.0", skills: [] },
      stripe: { description: "Payments and the documentation of Stripe, by MCP.", version: "1.0.0", skills: [] },
      supabase: { description: "Databases and functions of Supabase, by MCP.", version: "1.0.0", skills: [] },
    },
  },
  "nebula-protos/acme-plugins": {
    name: "acme-tools",
    plugins: {
      "deploy-helpers": { description: "Deploy a Stellar from a Proto.", version: "3.0.0", skills: ["deploy-stellar"] },
    },
  },
};

/** The plugins of the demo: the marketplaces and installed plugins of each level, "" for the global one. */
export interface DemoPlugins {
  marketplaces: Record<string, Record<string, { repository: string; ref: string | null }>>;
  installed: Record<string, Record<string, { enabled: boolean; version: string }>>;
}

/** What the demo starts with: two global marketplaces, a global plugin whose Skills are copied too, and one of shop, disabled. */
export function seedPlugins(): DemoPlugins {
  return {
    marketplaces: {
      "": {
        mattpocock: { repository: "mattpocock/skills", ref: null },
        "claude-plugins-official": { repository: "anthropics/claude-plugins-official", ref: null },
      },
      shop: { "acme-tools": { repository: "nebula-protos/acme-plugins", ref: "v2.1.0" } },
    },
    installed: {
      "": {
        "mattpocock-skills@mattpocock": { enabled: true, version: "1.3.0" },
        "commit-commands@claude-plugins-official": { enabled: true, version: "1.0.0" },
      },
      shop: { "deploy-helpers@acme-tools": { enabled: false, version: "2.1.0" } },
    },
  };
}

/** The marketplaces and plugins of a level, as nebula config plugin show prints them. */
export function showPlugins(state: DemoState, proto: string | null): PluginConfig {
  checkProto(state, proto);
  const level = proto ?? "";
  // A global plugin reaches every session: the Skills of every Proto would show twice in theirs.
  const copied = new Set(state.skills.filter((skill) => proto === null || skill.proto === null || skill.proto === proto).map((skill) => skill.name));
  const duplicates = (skills: string[]) => skills.filter((skill) => copied.has(skill)).sort();
  const offered = (id: string) => {
    const [name, marketplace] = id.split("@") as [string, string];
    const known = state.plugins.marketplaces[level]?.[marketplace] ?? state.plugins.marketplaces[""]?.[marketplace];
    return { name, marketplace, details: known ? CATALOG[known.repository]?.plugins[name] : undefined };
  };
  const installed = state.plugins.installed[level] ?? {};
  // The marketplaces of the level, and the global ones every level sees, as claude plugin does.
  const known = { ...state.plugins.marketplaces[""], ...state.plugins.marketplaces[level] };
  return {
    level: proto === null ? "global" : "proto",
    proto,
    settings: proto === null ? "/home/dev/.claude/settings.json" : `/home/dev/protos/${proto}/.claude/settings.json`,
    committed: proto === null ? null : false,
    error: null,
    marketplaces: Object.entries(state.plugins.marketplaces[level] ?? {})
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([name, { repository, ref }]) => ({ name, source: { source: "github", repo: repository, ...(ref ? { ref } : {}) }, repository, ref })),
    plugins: Object.entries(installed)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([id, { enabled, version }]) => {
        const { name, marketplace, details } = offered(id);
        const skills = [...(details?.skills ?? [])].sort();
        // The version its marketplace offers, as the clone gives it: newer than the installed one for mattpocock-skills.
        return { id, name, marketplace, version, available_version: details?.version ?? null, enabled, skills, duplicates: duplicates(skills) };
      }),
    available: Object.entries(known)
      .flatMap(([marketplace, { repository }]) =>
        Object.entries(CATALOG[repository]?.plugins ?? {}).map(([name, details]) => ({ id: `${name}@${marketplace}`, name, marketplace, details })),
      )
      .filter(({ id }) => !(id in installed))
      .sort((a, b) => a.id.localeCompare(b.id))
      .map(({ id, name, marketplace, details }) => {
        const skills = [...details.skills].sort();
        return { id, name, marketplace, description: details.description, version: details.version, skills, duplicates: duplicates(skills) };
      }),
  };
}

/** nebula config plugin marketplace add: an address of GitHub, maybe pinned on a ref, known to the demo. */
export function addMarketplace(state: DemoState, proto: string | null, address: string, ref: string | null): string {
  checkProto(state, proto);
  const match = /^(?:https:\/\/github\.com\/)?([A-Za-z0-9-]+\/[A-Za-z0-9._-]+?)(?:\.git)?(?:\/tree\/([^/\s]+)(\/\S*)?)?\/?$/.exec(address.trim());
  if (!match) throw new DemoError(`'${address}' is not an address of GitHub: give owner/repository, or https://github.com/owner/repository`);
  const [, repository, treeRef, path] = match as unknown as [string, string, string | undefined, string | undefined];
  if (path && path !== "/") throw new DemoError(`a marketplace is a whole repository: give ${repository}, not one of its folders`);
  if (ref !== null && treeRef !== undefined) throw new DemoError("give the ref once: in the address, or with --ref");
  const pinned = ref ?? treeRef ?? null;
  if (pinned !== null && !/^[A-Za-z0-9._][A-Za-z0-9._/-]*$/.test(pinned)) throw new DemoError(`invalid ref '${pinned}': give a branch, a tag or a commit`);
  const found = CATALOG[repository];
  if (!found) {
    throw new DemoError(`claude plugin marketplace failed: ✘ Failed to add marketplace: Failed to clone marketplace repository: git@github.com:${repository}.git`);
  }
  const level = proto ?? "";
  state.plugins.marketplaces[level] = { ...state.plugins.marketplaces[level], [found.name]: { repository, ref: pinned } };
  return done(`Added the marketplace ${repository}${pinned ? ` at ${pinned}` : ""}`, proto);
}

/** nebula config plugin marketplace remove: the marketplace, and the plugins installed from it at every level. */
export function removeMarketplace(state: DemoState, proto: string | null, name: string): string {
  checkProto(state, proto);
  checkName(name, "name of marketplace");
  const level = proto ?? "";
  if (!state.plugins.marketplaces[level]?.[name]) throw new DemoError(`claude plugin marketplace failed: ✘ Marketplace '${name}' not found`);
  delete state.plugins.marketplaces[level]![name];
  for (const plugins of Object.values(state.plugins.installed)) {
    for (const id of Object.keys(plugins)) if (id.endsWith(`@${name}`)) delete plugins[id];
  }
  return done(`Removed the marketplace ${name} and its plugins`, proto);
}

/** nebula config plugin install|enable|disable|update|uninstall, at the scope of the level. */
export function changePlugin(state: DemoState, proto: string | null, verb: PluginVerb, id: string): string {
  checkProto(state, proto);
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*@[A-Za-z0-9][A-Za-z0-9._-]*$/.test(id)) {
    throw new DemoError(`invalid plugin '${id}': use letters, digits, ., _ and -, as plugin@marketplace`);
  }
  const level = proto ?? "";
  const installed = (state.plugins.installed[level] ??= {});
  const scope = proto === null ? "user" : "project";
  if (verb === "install") {
    const [name, marketplace] = id.split("@") as [string, string];
    const known = state.plugins.marketplaces[level]?.[marketplace] ?? state.plugins.marketplaces[""]?.[marketplace];
    const details = known ? CATALOG[known.repository]?.plugins[name] : undefined;
    if (!details) throw new DemoError(`claude plugin install failed: Installing plugin "${id}"...✘ Failed to install plugin "${id}": Plugin "${name}" not found in marketplace "${marketplace}"`);
    installed[id] = { enabled: true, version: details.version };
  } else {
    const plugin = installed[id];
    if (!plugin) throw new DemoError(`claude plugin ${verb} failed: ✘ Plugin "${id}" is not installed at ${scope} scope`);
    if (verb === "enable" || verb === "disable") plugin.enabled = verb === "enable";
    if (verb === "uninstall") delete installed[id];
    if (verb === "update") {
      // claude plugin update installs the version its marketplace offers.
      const offered = showPlugins(state, proto).plugins.find((candidate) => candidate.id === id)?.available_version;
      if (offered) plugin.version = offered;
    }
  }
  const verbs: Record<PluginVerb, string> = { install: "Installed", enable: "Enabled", disable: "Disabled", update: "Updated", uninstall: "Uninstalled" };
  return done(`${verbs[verb]} the plugin ${id}`, proto);
}

/** After the deletion of a Proto: its marketplaces and plugins go with its folder. */
export function forgetProtoPlugins(state: DemoState, proto: string) {
  delete state.plugins.marketplaces[proto];
  delete state.plugins.installed[proto];
}

function done(what: string, proto: string | null): string {
  return proto === null
    ? `${what}: every Claude session loads it once restarted, the Nursery and the Pulsars included\n`
    : `${what}, not committed: the session of ${proto} loads it once restarted, its Pulsars once its .claude/settings.json is committed and pushed\n`;
}

function checkName(name: string, what: string) {
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(name)) throw new DemoError(`invalid ${what} '${name}': use letters, digits, ., _ and -`);
}

function checkProto(state: DemoState, proto: string | null) {
  if (proto !== null && !state.protos.some((candidate) => candidate.name === proto)) {
    throw new DemoError(`no Proto named '${proto}' in /home/dev/protos: see nebula proto list`);
  }
}
