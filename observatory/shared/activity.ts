// Shared by the server and the interface: the journal of the actions of the Observatory, Activity.

import type { PrivilegeVerb } from "./protos.ts";
import type { InstallStepName } from "./repositories.ts";

/** The actions on the containers of a Proto: each one has a route on a whole Proto. */
export const PROTO_ACTIONS = ["start", "stop", "restart"] as const;
export type ProtoAction = (typeof PROTO_ACTIONS)[number];

/** The actions on the Previews: each one has a route on a single service. */
export const PREVIEW_ACTIONS = ["expose", "unexpose"] as const;

/** The actions on a Claude session: each one has a route on the name of a Proto, or NURSERY. */
export const SESSION_ACTIONS = ["start", "stop", "restart"] as const;
export type SessionAction = (typeof SESSION_ACTIONS)[number];

/** The actions on a Claude session, as Activity lists them: apart from those on the containers. */
export const SESSION_ACTIVITY_ACTIONS = ["session-start", "session-stop", "session-restart"] as const satisfies readonly `session-${SessionAction}`[];

/** The name of the Nursery for the actions on its session, as for the CLI: never that of a Proto. */
export const NURSERY = "nursery";

/** Whether the action is on a Claude session, and with which verb of SESSION_ACTIONS; null otherwise. */
export function sessionAction(action: ActivityAction): SessionAction | null {
  return action.startsWith("session-") ? (action.slice("session-".length) as SessionAction) : null;
}

/** The code-server of a Proto (ADR 0031): started on demand, it stops itself once idle, or when asked. */
export const CODE_SERVER_ACTIONS = ["code-server-start", "code-server-stop"] as const;
export type CodeServerAction = (typeof CODE_SERVER_ACTIONS)[number];

/** Whether the action starts or stops the code-server of a Proto. */
export function isCodeServerAction(action: ActivityAction): action is CodeServerAction {
  return (CODE_SERVER_ACTIONS as readonly string[]).includes(action);
}

/** The birth and the end of a Proto: delete-with-volumes erases its volumes too, delete keeps them. */
export const LIFECYCLE_ACTIONS = ["create", "delete", "delete-with-volumes"] as const;

/** Whether the action deletes a Proto, its volumes kept or not. */
export function isDeletion(action: ActivityAction): boolean {
  return action === "delete" || action === "delete-with-volumes";
}

/** The actions on the disk of Docker, on no Proto: a clean, the deletion of a volume, the purge of the orphan ones. */
export const DISK_ACTIONS = ["docker-clean", "volume-delete", "volume-prune"] as const;

/** The actions on a single Pulsar of a Proto, besides its creation and its edit: each one has a route on it. */
export const PULSAR_ACTIONS = ["pause", "resume", "delete", "run"] as const;

/** The global switch of the Pulsars: each verb has a route, on no Proto. */
export const PULSARS_SWITCH = ["pause-all", "resume-all"] as const;
export type PulsarsSwitchAction = `pulsars-${(typeof PULSARS_SWITCH)[number]}`;
const PULSARS_SWITCH_ACTIONS = PULSARS_SWITCH.map((verb) => `pulsars-${verb}` as const);

/** The actions on a single Pulsar, as Activity lists them. */
export const SINGLE_PULSAR_ACTIONS = [
  "pulsar-create",
  "pulsar-edit",
  ...PULSAR_ACTIONS.map((action) => `pulsar-${action}` as const),
] as const;
export type PulsarAction = (typeof SINGLE_PULSAR_ACTIONS)[number];

/** Whether the action pauses or resumes all the Pulsars, on no Proto. */
export function isPulsarsSwitch(action: ActivityAction): action is PulsarsSwitchAction {
  return (PULSARS_SWITCH_ACTIONS as readonly string[]).includes(action);
}

/**
 * What the sync of the Guests with Cloudflare Access writes itself, on no Proto: the end of the access
 * of a Guest, cut at its time, and a sync that failed (ADR 0020).
 */
export const GUESTS_SYNC_ACTIONS = ["guest-expire", "guests-sync"] as const;

/** The actions on a single Guest: each one has a route on its email, except its invitation. */
export const GUEST_ACTIONS = ["guest-invite", "guest-extend", "guest-protos", "guest-remove"] as const;

/** The setting "Require MFA of the Guests" of a Proto, turned on or off: a route on the Proto. */
export const SHARING_ACTIONS = ["sharing-mfa-on", "sharing-mfa-off"] as const;

/**
 * The actions on the Skills (ADR 0021): global with no Proto, or of a Proto. skill-overwrite is an
 * update that overwrites the changes made in place since installed.
 */
export const SKILL_ACTIONS = ["skill-add", "skill-update", "skill-overwrite", "skill-remove"] as const;

/** The update of Skills: skill-overwrite when it overwrites the changes made in place. */
export function skillUpdateAction(force: boolean): "skill-update" | "skill-overwrite" {
  return force ? "skill-overwrite" : "skill-update";
}

/** The updates of Skills: of a Skill (skills), or of every Skill of the level from a source (source). */
export function isSkillUpdate(action: ActivityAction): boolean {
  return action === "skill-update" || action === "skill-overwrite";
}

/** Whether the action is on Skills. */
export function isSkillAction(action: ActivityAction): boolean {
  return (SKILL_ACTIONS as readonly string[]).includes(action);
}

/** The changes of the MCP servers of a level (ADR 0022), each on one server (mcp), its tokens included. */
export const MCP_ACTIONS = ["config-mcp-add", "config-mcp-edit", "config-mcp-remove"] as const;
export type McpAction = (typeof MCP_ACTIONS)[number];

/** Whether the action changes an MCP server. */
export function isMcpAction(action: ActivityAction): action is McpAction {
  return (MCP_ACTIONS as readonly string[]).includes(action);
}

/** The changes of the marketplaces of plugins of a level, each on one (marketplace): its address when added, its name when removed. */
export const MARKETPLACE_ACTIONS = ["config-marketplace-add", "config-marketplace-remove"] as const;

/** The changes of the plugins of a level, each on one (plugin, as plugin@marketplace), through claude plugin. */
export const PLUGIN_ACTIONS = [
  "config-plugin-install",
  "config-plugin-enable",
  "config-plugin-disable",
  "config-plugin-update",
  "config-plugin-uninstall",
] as const;
export type PluginAction = (typeof PLUGIN_ACTIONS)[number] | (typeof MARKETPLACE_ACTIONS)[number];

/** Whether the action changes a marketplace or a plugin. */
export function isPluginAction(action: ActivityAction): action is PluginAction {
  return (PLUGIN_ACTIONS as readonly string[]).includes(action) || (MARKETPLACE_ACTIONS as readonly string[]).includes(action);
}

/**
 * The changes of the configuration of Claude (ADR 0021), global with no Proto, or of a Proto: its
 * settings.json, its CLAUDE.md, its MCP servers, its plugins. Each takes effect once the sessions it
 * concerns restart.
 */
export const CONFIG_ACTIONS = ["config-settings", "config-claude-md", ...MCP_ACTIONS, ...MARKETPLACE_ACTIONS, ...PLUGIN_ACTIONS] as const;
export type ConfigAction = (typeof CONFIG_ACTIONS)[number];

/** Whether the action changes the configuration of Claude. */
export function isConfigAction(action: ActivityAction): action is ConfigAction {
  return (CONFIG_ACTIONS as readonly string[]).includes(action);
}

/**
 * The Privileged Protos (ADR 0030): a request, written by the warden for an enclosure or by the CLI for a terminal, and
 * what the owner decides of it, each with the reason of the request it is about.
 */
export const PRIVILEGED_ACTIONS = [
  "privileged-request",
  "privileged-approve",
  "privileged-deny",
  "privileged-grant",
  "privileged-revoke",
] as const satisfies readonly `privileged-${"request" | PrivilegeVerb}`[];
export type PrivilegedAction = (typeof PRIVILEGED_ACTIONS)[number];

/** Whether the action is about a Privileged Proto. */
export function isPrivilegedAction(action: ActivityAction): action is PrivilegedAction {
  return (PRIVILEGED_ACTIONS as readonly string[]).includes(action);
}

/** The ceiling of memory of a Proto (ADR 0032), its own or the default one again: a route on the Proto. */
export const RESOURCE_ACTIONS = ["memory-limit"] as const;

/**
 * The changes of the variables of a Proto, its .env, each on one variable (variable), by its name alone: never its value.
 * Its containers read it once recreated.
 */
export const ENV_ACTIONS = ["env-set", "env-generate", "env-remove"] as const;
export type EnvAction = (typeof ENV_ACTIONS)[number];

/** Whether the action changes a variable of a Proto. */
export function isEnvAction(action: ActivityAction): action is EnvAction {
  return (ENV_ACTIONS as readonly string[]).includes(action);
}

/**
 * The changes of the Blueprint of a Proto (ADR 0033), its nebula.blueprint.yml: written from its state, or a variable
 * declared in it (variable), or the names of its .env it lacked (no variable). Never a value.
 */
export const BLUEPRINT_ACTIONS = ["blueprint-export", "blueprint-declare"] as const;

/**
 * The Charts of a Proto (ADR 0034), each on one Chart (chart): its creation, a write refused (the file changed since it
 * was read, an unreadable Chart...), its renaming (to renamed) and its removal. Never an ordinary write: git keeps their
 * trace.
 */
export const CHART_ACTIONS = ["chart-create", "chart-write", "chart-rename", "chart-remove"] as const;
export type ChartAction = (typeof CHART_ACTIONS)[number];

/** Whether the action is on a Chart. */
export function isChartAction(action: ActivityAction): action is ChartAction {
  return (CHART_ACTIONS as readonly string[]).includes(action);
}

/**
 * The GitHub connections (ADR 0035), each on an account of GitHub (account): its start, and its completion with the code
 * of GitHub; a return of GitHub that is refused is a completion without an account; its disconnection, forgotten when its
 * App could stay installed on GitHub, and its reconnection, by a new key or the start of a new App. Never a code, a key nor
 * a token.
 */
export const CONNECTION_ACTIONS = ["connection-start", "connection-complete", "connection-disconnect", "connection-forget", "connection-reconnect"] as const;
export type ConnectionAction = (typeof CONNECTION_ACTIONS)[number];

/** Whether the action is on a GitHub connection. */
export function isConnectionAction(action: ActivityAction): action is ConnectionAction {
  return (CONNECTION_ACTIONS as readonly string[]).includes(action);
}

/** A request of a Proto to its Docker that the warden refused (ADR 0026): written by the warden alone. */
export const DOCKER_ACTIONS = ["docker"] as const;

/** A command of nebula the enclosure of a Proto asked for, and the warden refused (ADR 0027): written by the warden alone. */
export const COMMAND_ACTIONS = ["nebula"] as const;

/**
 * The steps of the installation of a repository as a Proto (spec #174), each written by the CLI itself with the origin
 * blueprint: one action per step of INSTALL_STEPS.
 */
export const INSTALL_ACTIONS = [
  "install-clone",
  "install-folder",
  "install-trust",
  "install-env",
  "install-mcp-tokens",
  "install-mcp-servers",
  "install-session",
  "install-memory-limit",
  "install-compose",
  "install-previews",
  "install-pulsars",
  "install-privileged",
] as const satisfies readonly `install-${InstallStepName}`[];
export type InstallAction = (typeof INSTALL_ACTIONS)[number];

/** Whether the action is a step of the installation of a repository as a Proto. */
export function isInstallAction(action: ActivityAction): action is InstallAction {
  return (INSTALL_ACTIONS as readonly string[]).includes(action);
}

/** What the Observatory does, through the nebula CLI: the actions on the containers, the Previews, the Claude sessions and the code-servers, the birth and the end of a Proto, those on the disk of Docker, on the Pulsars, on the Skills and on the configuration of Claude; the actions on the Guests, in their state file; and what the sync of the Guests writes. */
export const ACTIVITY_ACTIONS = [
  ...PROTO_ACTIONS,
  ...PREVIEW_ACTIONS,
  ...SESSION_ACTIVITY_ACTIONS,
  ...CODE_SERVER_ACTIONS,
  ...LIFECYCLE_ACTIONS,
  ...DISK_ACTIONS,
  ...SINGLE_PULSAR_ACTIONS,
  ...PULSARS_SWITCH_ACTIONS,
  ...GUEST_ACTIONS,
  ...SHARING_ACTIONS,
  ...GUESTS_SYNC_ACTIONS,
  ...SKILL_ACTIONS,
  ...CONFIG_ACTIONS,
  ...PRIVILEGED_ACTIONS,
  ...RESOURCE_ACTIONS,
  ...ENV_ACTIONS,
  ...BLUEPRINT_ACTIONS,
  ...CHART_ACTIONS,
  ...CONNECTION_ACTIONS,
  ...DOCKER_ACTIONS,
  ...COMMAND_ACTIONS,
  ...INSTALL_ACTIONS,
] as const;
export type ActivityAction = (typeof ACTIVITY_ACTIONS)[number];

/** An action, on a whole Proto, a single service or Pulsar of it, the disk of Docker, or all the Pulsars. */
export interface ActionTarget {
  action: ActivityAction;
  /** The Proto it acts on; NURSERY for the session of the Nursery; null for the disk of Docker and all the Pulsars. */
  proto: string | null;
  /** The single service it acts on; null for the whole Proto. */
  service: string | null;
  /** The volumes it deletes, for volume-delete and volume-prune; absent otherwise. */
  volumes?: string[];
  /** The Pulsar it acts on, for the actions on a single Pulsar; absent otherwise. */
  pulsar?: string;
  /** The email of the Guest it is about, for the actions on a single Guest and guest-expire; absent otherwise. */
  guest?: string;
  /** The Protos it gives a Guest, for guest-invite and guest-protos; absent otherwise. */
  protos?: string[];
  /** The Skills it installs, updates or removes, for the actions on Skills; absent for an update of a source, and otherwise. */
  skills?: string[];
  /** The address of the source it installs Skills from, or updates them from, as given; absent otherwise. */
  source?: string;
  /** The MCP server it adds, edits or removes, for the actions on one; absent otherwise. Never a token. */
  mcp?: string;
  /** The plugin it acts on, as plugin@marketplace, for the actions on one; absent otherwise. */
  plugin?: string;
  /** The marketplace it adds (its address, #ref when pinned) or removes (its name); absent otherwise. */
  marketplace?: string;
  /** The reason of the request to make the Proto a Privileged Proto, for the actions on one; absent without one. */
  reason?: string;
  /** The variable of the .env it sets, generates or removes, or declares in the Blueprint, for the actions on one; absent otherwise. Never a value. */
  variable?: string;
  /** The Chart it creates, writes, renames or removes, for the actions on one; absent otherwise. */
  chart?: string;
  /** The new name of the Chart it renames, for chart-rename; absent otherwise. */
  renamed?: string;
  /** The bytes a clean of Docker truly freed, for a docker-clean that succeeded; absent otherwise. */
  freed?: number;
  /** The account of GitHub it connects, for the actions on a GitHub connection; absent for a return refused, and otherwise. */
  account?: string;
}

/** The key of the actions on the disk of Docker: never the name of a Proto, which has no colon. */
export const DOCKER_DISK = ":docker";

/** The key of the global switch of the Pulsars, apart from the disk of Docker. */
export const ALL_PULSARS = ":pulsars";

/** The key of what touches the Guests, on no Proto. */
export const ALL_GUESTS = ":guests";

/** The key of the actions on the global Skills, on no Proto. */
export const GLOBAL_SKILLS = ":skills";

/** The key of the changes of the global configuration of Claude, on no Proto. */
export const GLOBAL_CONFIG = ":config";

/** The key of the actions on the GitHub connections, on no Proto. */
export const GITHUB_CONNECTIONS = ":github";

const ALL_GUESTS_ACTIONS: readonly string[] = [...GUEST_ACTIONS, ...SHARING_ACTIONS, ...GUESTS_SYNC_ACTIONS];

/** Whether the action is about the Guests, their state file, rather than a Proto: the setting of a Proto included. */
export function isGuestsAction(action: ActivityAction): boolean {
  return ALL_GUESTS_ACTIONS.includes(action);
}

/** The key of the actions on a Pulsar: <proto>.<pulsar> as the CLI names it, never that of a Proto, which has no dot. */
export function pulsarKey(proto: string, pulsar: string): string {
  return `${proto}.${pulsar}`;
}

/** The key of the actions on a Chart, apart from the containers of its Proto: never that of a Proto, which has no colon. */
export function chartKey(proto: string, chart: string): string {
  return `${proto}:chart:${chart}`;
}

/**
 * What an action runs on, one at a time: its Proto; a Pulsar (pulsarKey), apart from the containers
 * of its Proto; the disk of Docker; all the Pulsars; the Guests, the setting of a Proto included,
 * since they share one state file; the GitHub connections; the global Skills; or the global configuration of Claude.
 */
export function actionKey(target: ActionTarget): string {
  if (isGuestsAction(target.action)) return ALL_GUESTS;
  if (isConnectionAction(target.action)) return GITHUB_CONNECTIONS;
  if (isSkillAction(target.action) && target.proto === null) return GLOBAL_SKILLS;
  if (isConfigAction(target.action) && target.proto === null) return GLOBAL_CONFIG;
  if (target.pulsar !== undefined) return pulsarKey(target.proto!, target.pulsar);
  if (target.chart !== undefined) return chartKey(target.proto!, target.chart);
  if (target.proto !== null) return target.proto;
  return isPulsarsSwitch(target.action) ? ALL_PULSARS : DOCKER_DISK;
}

/**
 * Who asked for an action: the Observatory, which writes its own actions in Activity, a terminal through the
 * nebula CLI (cli), the Eyepiece, a Proto through its Docker (docker), the Claude session of a Proto from its
 * enclosure (session), its code-server with the same rights (code-server, ADR 0031), the Nursery from its own
 * (nursery), or a Pulse from its throwaway enclosure (pulse). The CLI
 * writes the refusals of its guard of the compose files, asked from a terminal or the Eyepiece; the warden those of the
 * requests of a Proto to its Docker (ADR 0026), and each command an enclosure asks for, refused or not (ADR 0027,
 * ADR 0029); a Pulse is refused every command (ADR 0018). The steps of the installation of a repository as a Proto have the
 * origin blueprint, whoever asked for it (spec #174).
 */
export const ACTIVITY_ORIGINS = ["observatory", "cli", "eyepiece", "docker", "session", "code-server", "nursery", "pulse", "blueprint"] as const;
export type ActivityOrigin = (typeof ACTIVITY_ORIGINS)[number];

/** The option the Observatory gives the commands of the CLI that launch a compose file: it writes their refusal in Activity itself, once. */
export const OBSERVATORY_ORIGIN_OPTION = "--origin=observatory";

export interface ActivityEntry extends ActionTarget {
  id: number;
  /** When the action was asked, in milliseconds since the epoch. */
  at: number;
  /** Who asked for it; observatory for the entries written before the origin was. */
  origin: ActivityOrigin;
  result: "succeeded" | "failed";
  /** The message of the CLI when it failed; null otherwise. */
  error: string | null;
}

/** The entries the journal of the Activity page loads at once (spec #195): the page stays quick with thousands of them. */
export const ACTIVITY_PAGE_SIZE = 30;

/** The most entries a page of the journal may ask for at once. */
export const ACTIVITY_MAX_PAGE = 100;

/** The Proto filter for the entries on no Proto: never the name of a Proto, which has no colon. */
export const NO_PROTO = ":none";

/**
 * What a filter on the result keeps: the actions that succeeded, those that failed (refusals included), or the
 * refusals alone (isRefusal).
 */
export const ACTIVITY_RESULTS = ["succeeded", "failed", "refused"] as const;
export type ActivityResultFilter = (typeof ACTIVITY_RESULTS)[number];

/** The order of the journal: newest first, as it always was, or oldest first. */
export const ACTIVITY_ORDERS = ["newest", "oldest"] as const;
export type ActivityOrder = (typeof ACTIVITY_ORDERS)[number];

/** The actions on a compose file the guard of the CLI checks, and refuses with the exit status 5 (ADR 0025). */
const GUARDED_ACTIONS: readonly string[] = [...PROTO_ACTIONS, ...PREVIEW_ACTIONS];

/**
 * Whether a failed entry is a refusal of the platform rather than a failure: a request of a Proto to its Docker the warden
 * refused (docker), a command an enclosure asked for and the warden refused (nebula), or a compose file the guard of the
 * CLI refused, asked from anywhere but the Observatory. The Observatory writes the failures of its own actions, the
 * guard's included, as failures: they stay failures here. The server counts them by the same rule, in SQL (REFUSAL_SQL).
 */
export function isRefusal(entry: Pick<ActivityEntry, "action" | "origin" | "result">): boolean {
  if (entry.result !== "failed") return false;
  if (entry.action === "docker" || entry.action === "nebula") return true;
  return GUARDED_ACTIONS.includes(entry.action) && entry.origin !== "observatory";
}

/** The SQL twin of isRefusal, on the columns of the table activity: an origin absent is the Observatory's. */
export const REFUSAL_SQL = `(result = 'failed' AND (action IN ('docker', 'nebula') OR (action IN (${GUARDED_ACTIONS.map((action) => `'${action}'`).join(", ")}) AND COALESCE(origin, 'observatory') <> 'observatory')))`;

/**
 * The filters of the journal, each absent for all: a Proto by its name, NURSERY for the Nursery (its session and the
 * commands it asked for, on no Proto) or NO_PROTO for the other entries on no Proto; who asked; the action; the result.
 */
export interface ActivityFilters {
  proto?: string;
  origin?: ActivityOrigin;
  action?: ActivityAction;
  result?: ActivityResultFilter;
}

/** How many entries match the filters but that of the result: all, succeeded, failed (refusals included), refused. */
export interface ActivityCounts {
  all: number;
  succeeded: number;
  failed: number;
  refused: number;
}

/** What the journal holds over the retention, to offer as filters: never more than what is in it. */
export interface ActivityFacets {
  /** The Protos of its entries, NURSERY included, sorted; NO_PROTO last when some entry is on no Proto. */
  protos: string[];
  /** Its actions, in the order of ACTIVITY_ACTIONS. */
  actions: ActivityAction[];
  /** Who asked, in the order of ACTIVITY_ORIGINS. */
  origins: ActivityOrigin[];
}

/** A page of the journal: GET /api/activity?limit=30&after=<next>, with the filters and the order. */
export interface ActivityPage {
  entries: ActivityEntry[];
  /** The cursor of the next page, for after; null on the last one. */
  next: string | null;
  counts: ActivityCounts;
  facets: ActivityFacets;
}

/** A day of the journal, in the time zone of the server: how many entries it holds, and how many are refusals. */
export interface ActivityDay {
  /** YYYY-MM-DD. */
  day: string;
  count: number;
  refusals: number;
}

/** The entries per day over the retention: GET /api/activity/days. Days without an entry are left out. */
export interface ActivityDays {
  /** Today, YYYY-MM-DD, in the time zone of the server. */
  today: string;
  /** The oldest day the retention still keeps, partly: those before it are purged. */
  kept: string;
  /** The time zone the days are counted in: that of the server. */
  timezone: string;
  days: ActivityDay[];
}
