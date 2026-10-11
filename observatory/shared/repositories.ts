// Shared by the server and the interface: the repositories of the organization of the Protos, and the installation of
// one as a Proto (spec #174), as the nebula CLI gives them (nebula proto repositories --help, nebula proto install --help).

import type { BlueprintCheck } from "./blueprint.ts";
import type { McpServerConfig } from "./mcp.ts";
import type { SourceSkill } from "./skills.ts";

/**
 * installable; proto: already a Proto, never installed again; invalid: its name is no name of a Proto, is reserved, or
 * is the subdomain of a Preview (rename it on GitHub); archived.
 */
export const REPOSITORY_STATUSES = ["installable", "proto", "invalid", "archived"] as const;
export type RepositoryStatus = (typeof REPOSITORY_STATUSES)[number];

/**
 * The steps of an installation, in their order, each written in Activity as install-<step> with the origin blueprint.
 * The tickets that follow add theirs (the .env and the MCP tokens before the session; the ceiling of memory, the
 * compose, the Previews, the Pulsars and the request for a Privileged Proto after it), each with its action.
 */
export const INSTALL_STEPS = [
  "clone",
  "folder",
  "trust",
  "env",
  "mcp-tokens",
  "mcp-servers",
  "session",
  "memory-limit",
  "compose",
  "previews",
  "pulsars",
  "privileged",
] as const;
export type InstallStepName = (typeof INSTALL_STEPS)[number];

/** pending: not run yet; done; failed; skipped: waits for a step that did not end. */
export const INSTALL_STEP_STATUSES = ["pending", "done", "failed", "skipped"] as const;
export type InstallStepStatus = (typeof INSTALL_STEP_STATUSES)[number];

/** The exit status of nebula proto install when a step failed: its result is printed all the same. */
export const INSTALL_INCOMPLETE_STATUS = 7;

export interface InstallStep {
  name: InstallStepName;
  status: InstallStepStatus;
  /** What it did, once done; null otherwise. */
  message: string | null;
  /** Why it failed, or what it waits for; null otherwise. */
  error: string | null;
}

/** The result of an installation, step by step, as nebula proto install --accept --json prints it. */
export interface InstallResult {
  proto: string;
  repository: string;
  commit: string | null;
  complete: boolean;
  steps: InstallStep[];
}

/** A repository of the organization, as nebula proto repositories --json lists it: never what it holds. */
export interface Repository {
  name: string;
  url: string;
  description: string | null;
  private: boolean;
  archived: boolean;
  default_branch: string | null;
  status: RepositoryStatus;
  /** Why it cannot be installed, and how to fix it on GitHub; null when it can. */
  reason: string | null;
  /** The result of its installation, while the Proto keeps one; null otherwise. */
  install: InstallResult | null;
}

export interface RepositoryList {
  organization: string;
  repositories: Repository[];
}

/**
 * What the selection of an installation ticks; a key left out takes its value of the plan. env and mcp_tokens hold values:
 * the CLI never saves, prints nor writes them in Activity, and asks for them again to run their step again.
 */
export interface InstallSelection {
  /** The servers of the .mcp.json to approve; the others are disabled. */
  mcp_servers: string[];
  /** false installs the Proto bare: its Blueprint is not read. */
  blueprint: boolean;
  /** The values of the variables of its Blueprint by name: required for each to provide, over its default or a random value otherwise. */
  env: Record<string, string>;
  /** The values of the MCP tokens by name, the Proto's alone (ADR 0022). */
  mcp_tokens: Record<string, string>;
  /** true: the ceiling of memory its Blueprint suggests; false: refused, the default ceiling of Nebula; else a size. */
  memory_max: boolean | string;
  /** true: every Preview of its Blueprint on its suggested subdomain; else those to expose, on the subdomain given. */
  previews: true | SelectedPreview[];
  /** The Pulsars of its Blueprint to enable: the others are created paused, none runs before it is read. */
  pulsars: string[];
}

/** A Preview of its Blueprint the selection exposes: on the subdomain given, else on its suggested one. */
export interface SelectedPreview {
  service: string;
  subdomain?: string | null;
}

/** A Preview of the Blueprint of a repository, on the subdomain it suggests, checked against this Nebula. */
export interface PlanPreview {
  service: string;
  /** The port it listens on inside its container; null: the one the service declares. */
  port: number | null;
  /** Its own in the Blueprint, else the name of the Proto for the first Preview, <proto>-<service> after. */
  subdomain: string;
  /** Why nebula proto expose would refuse it: reserved, taken by another Proto or its Previews; null when free. */
  subdomain_error: string | null;
}

/** The selection checked against the state of Nebula, as nebula proto install --check --json gives it. */
export interface SelectionCheck {
  proto: string;
  previews: { service: string; subdomain: string; subdomain_error: string | null }[];
  memory_max_error: string | null;
}

/** The steps that take values of the selection the CLI never saves: run again, they need them given again. */
export const SECRET_STEPS: readonly InstallStepName[] = ["env", "mcp-tokens"];

/** The Blueprint of a repository, as --plan reads it at its commit: its check, its Previews against its compose file. */
export interface PlanBlueprint {
  /** nebula.blueprint.yml */
  path: string;
  url: string;
  check: BlueprintCheck;
}

/** A token the servers of the .mcp.json of a repository reference, or its Blueprint declares. */
export interface PlanToken {
  /** NEBULA_MCP_... */
  name: string;
  /** As its Blueprint declares it; null otherwise. */
  description: string | null;
  /** The servers that reference it: none, and nothing keeps it. */
  servers: string[];
  /** Whether a global token of that name exists: then it needs none of its own. */
  global: boolean;
}

export interface PlanHook {
  file: string;
  event: string;
  matcher: string | null;
  type: string | null;
  /** What it runs: its command, its prompt or its URL. */
  command: string;
}

export interface PlanPlugin {
  file: string;
  plugin: string;
  enabled: boolean;
}

export interface PlanMarketplace {
  file: string;
  name: string;
  repository: string | null;
  ref: string | null;
  source: Record<string, unknown>;
}

export interface PlanMcpServer {
  name: string;
  config: McpServerConfig;
  /** The ${VAR} without a default it references. */
  variables: string[];
  /** Why Claude Code could not start it; null otherwise. */
  error: string | null;
}

/** What installing a repository would bring, as nebula proto install --plan --json reads it: nothing is changed. */
export interface InstallPlan {
  proto: string;
  repository: string;
  url: string;
  default_branch: string | null;
  /** The commit it was read at; null when it cannot be installed, and nothing was read. */
  commit: string | null;
  status: RepositoryStatus;
  reason: string | null;
  installable: boolean;
  steps: InstallStepName[];
  /** The selection when given nothing: no sensitive element ticked. */
  selection: InstallSelection;
  claude_md: { path: string; url: string } | null;
  hooks: PlanHook[];
  plugins: PlanPlugin[];
  marketplaces: PlanMarketplace[];
  mcp_servers: PlanMcpServer[];
  skills: SourceSkill[];
  /** What could not be read: a file that is no JSON, a symbolic link. */
  errors: string[];
  /** Its Blueprint, checked; null without one, and the Proto is installed bare. */
  blueprint: PlanBlueprint | null;
  /** The tokens its MCP servers reference, then those its Blueprint declares alone. */
  mcp_tokens: PlanToken[];
  /** The Previews of its valid Blueprint, each on its suggested subdomain; empty otherwise. */
  previews: PlanPreview[];
  /** A Preview is served on https://<subdomain>.<domain>. */
  domain: string;
  /** The ceiling of memory its Blueprint suggests; null without one. */
  memory_max: string | null;
  /** Why nebula proto limit would refuse it on this server; null otherwise. */
  memory_max_error: string | null;
}
