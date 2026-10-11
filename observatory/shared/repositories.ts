// Shared by the server and the interface: the repositories of the organization of the Protos, and the installation of
// one as a Proto (spec #174), as the nebula CLI gives them (nebula proto repositories --help, nebula proto install --help).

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
export const INSTALL_STEPS = ["clone", "folder", "trust", "mcp-servers", "session"] as const;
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

/** What the selection of an installation ticks; a key left out takes its value of the plan. */
export interface InstallSelection {
  /** The servers of the .mcp.json to approve; the others are disabled. */
  mcp_servers: string[];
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
}
