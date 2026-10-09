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
  /** Its repository on GitHub; null without a remote there. */
  github: string | null;
  /** Whether it is a Privileged Proto (ADR 0030); absent from an older CLI. */
  privileged?: boolean;
  /** The request to make it one, waiting for the owner; null without one, absent from an older CLI. */
  privileged_request?: PrivilegeRequest | null;
  /** Whether its code-server runs (ADR 0031); absent from an older CLI. */
  code_server?: CodeServerState;
}

/** Whether the code-server of a Proto runs: started on demand, it stops itself once idle. */
export type CodeServerState = "running" | "stopped";

/** A request to make a Proto a Privileged Proto, as nebula proto list --json gives it. */
export interface PrivilegeRequest {
  /** Why it needs it, as the one who asked wrote it: one line. */
  reason: string;
  /** Who asked: a terminal (cli), the Claude session of the Proto (session), its code-server, or the Nursery. */
  origin: "cli" | "session" | "code-server" | "nursery";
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
