// Shared by the server and the interface: the state of the Protos, as nebula proto list --json
// gives it (its format is in nebula proto list --help), and as the API serves it.

export type ProtoStatus = "running" | "stopped" | "partial";

export interface ProtoService {
  name: string;
  /** The state of its container (running, exited, created...), or "absent" without one. */
  state: string;
  /** healthy, unhealthy or starting with a healthcheck; null without one. */
  health: string | null;
}

export interface ProtoPreview {
  /** null for a route of an override that nebula did not generate. */
  service: string | null;
  url: string;
  port: number | null;
}

/** A Proto as nebula proto list --json gives it. */
export interface CliProto {
  name: string;
  /** Its folder on the server. */
  path: string;
  status: ProtoStatus;
  services: ProtoService[];
  /** Why Docker Compose cannot read its compose file; null otherwise. */
  error: string | null;
  previews: ProtoPreview[];
  /** The state of its Claude session (claude-rc@<name>), from systemctl is-active. */
  session: string;
  /** When its active session started, in UTC; null otherwise, absent from an older CLI. */
  session_started?: string | null;
  /** Its repository on GitHub: the one it is linked to, else its remote; null without one. */
  github: string | null;
  /** Its access to the repository it is linked to (ADR 0035); null without a link, absent from an older CLI. */
  github_access?: ProtoGithubAccess | null;
  /** Whether it is a Privileged Proto (ADR 0030); absent from an older CLI. */
  privileged?: boolean;
  /** The request to make it one, waiting for the owner; null without one, absent from an older CLI. */
  privileged_request?: PrivilegeRequest | null;
  /** Whether its code-server runs (ADR 0031); absent from an older CLI. */
  code_server?: CodeServerState;
  /** Its memory, its enclosure and its containers together (ADR 0032); absent from an older CLI. */
  memory?: ProtoMemory | null;
}

/** Why a Proto has no access to its repository, as GitHub says it: an outage of GitHub never is a cause. */
export const GITHUB_LOSSES = ["needs-key", "missing", "suspended", "permissions", "disconnected", "unknown-connection", "repository", "transferred", "forbidden"] as const;
export type GithubLoss = (typeof GITHUB_LOSSES)[number];

/** The access of a Proto to the repository it is linked to, as nebula proto list --json gives it, as last read on GitHub. */
export interface ProtoGithubAccess {
  /** The id of its connection. */
  connection: string;
  /** null when nebula no longer knows the connection. */
  account: string | null;
  /** Its full name as last read; null until it is. */
  repository: string | null;
  state: "active" | "lost" | null;
  cause: GithubLoss | null;
  /** The cause in the words of the CLI. */
  reason: string | null;
  /** When the loss of a repository was seen. */
  since: string | null;
  read_at: string | null;
  /** Why GitHub could not be read since: its state is the last known one, never a loss. */
  error: string | null;
  /** Whether the origin of its folder names another repository: it was renamed on GitHub. */
  origin_outdated: boolean;
}

/** The memory of a Proto, as nebula proto list --json gives it, in bytes. */
export interface ProtoMemory {
  /** Its ceiling: a container that would go beyond it is killed; null when the CLI cannot read the memory of the server. */
  limit: number | null;
  /** Whether the ceiling is its own (nebula proto limit), or the default one of every Proto. */
  custom: boolean;
  /** The ceiling of every Proto without its own; null as limit. */
  default: number | null;
  /** What its enclosure and its containers use now, without the cache of files the kernel takes back first; null while none of them runs. */
  used: number | null;
  /** The processes the kernel killed for going beyond the ceiling in the last 24 hours. */
  oom_kills: number;
}

/** The smallest ceiling of memory a Proto may have, as the CLI checks it: 512 MiB. */
export const MIN_PROTO_MEMORY = 512 * 2 ** 20;
/** From this share of its ceiling on, a Proto is shown near it. */
export const NEAR_MEMORY_LIMIT = 0.9;

/**
 * Whether a Proto reached its ceiling of memory: killed when the kernel killed a process of it for going beyond it, near
 * when it uses most of it; null otherwise, and without a ceiling known.
 */
export function memoryAlert(memory: ProtoMemory | null | undefined): "killed" | "near" | null {
  if (!memory) return null;
  if (memory.oom_kills > 0) return "killed";
  if (memory.limit && memory.used !== null && memory.used >= memory.limit * NEAR_MEMORY_LIMIT) return "near";
  return null;
}

/** Whether the code-server of a Proto runs: started on demand, it stops itself once idle. */
export type CodeServerState = "running" | "stopped";

/** A request to make a Proto a Privileged Proto, as nebula proto list --json gives it. */
export interface PrivilegeRequest {
  /** Why it needs it, as the one who asked wrote it: one line. */
  reason: string;
  /**
   * Who asked: a terminal (cli), the Claude session of the Proto (session), its code-server, the Nursery, or the
   * installation of its repository, from its Blueprint (blueprint).
   */
  origin: "cli" | "session" | "code-server" | "nursery" | "blueprint";
  /** When, in UTC. */
  at: string;
}

/**
 * What the owner decides of a Privileged Proto, each after typing the password again: approve or refuse (deny) the
 * request, make a Proto privileged without one (grant), revoke it. Asking for one is done from a terminal or an
 * enclosure, never from the Observatory.
 */
export const PRIVILEGE_VERBS = ["approve", "deny", "grant", "revoke"] as const;
export type PrivilegeVerb = (typeof PRIVILEGE_VERBS)[number];

/**
 * Whether an active Claude session started before a change of the configuration it reads: it reads
 * the change once restarted. Never restarted by Nebula itself.
 */
export interface RestartNeeded {
  restartNeeded: boolean;
}

/**
 * A Proto as the API serves it: with the link to its own code-server, opened on its folder, whether that code-server
 * runs, and whether its session must restart; never privileged, and without a request, when an older CLI does not tell.
 */
export interface Proto extends CliProto, RestartNeeded {
  /** https://code.<domain>/<proto>/?folder=<its folder>: served while its code-server runs (ADR 0031). */
  codeServerUrl: string;
  code_server: CodeServerState;
  privileged: boolean;
  privileged_request: PrivilegeRequest | null;
  /** null when an older CLI does not tell. */
  memory: ProtoMemory | null;
}

/** The Nursery, as nebula proto list --json gives it. */
export interface CliNursery {
  /** The state of its Claude session (claude-rc@nursery), from systemctl is-active; unknown from an older CLI. */
  session: string;
  /** When its active session started, in UTC; null otherwise, absent from an older CLI. */
  session_started?: string | null;
}

/** The Nursery as the API serves it. */
export interface Nursery extends CliNursery, RestartNeeded {}

/** What the API serves of the Protos, and sends live: them, and the Nursery. */
export interface ProtosState {
  protos: Proto[];
  nursery: Nursery;
}

/**
 * What nebula proto expose would propose for a service, as nebula proto expose --propose gives it
 * (its format is in nebula proto expose --help).
 */
export interface PreviewProposal {
  proto: string;
  service: string;
  /** Whether the service is already a Preview: then subdomain and port are its own. */
  exposed: boolean;
  subdomain: string;
  /** Why the CLI would refuse that subdomain (reserved, or taken); null otherwise. In snake_case, as the CLI writes it. */
  subdomain_error: string | null;
  /** The Preview is served on https://<subdomain>.<domain>. */
  domain: string;
  /** The first port the service declares; null when it declares none. */
  port: number | null;
  /** Every TCP port the service declares. */
  ports: number[];
}
