// Shared by the server and the interface: the GitHub connections (ADR 0035), the accounts of GitHub Nebula reaches, each
// by a private GitHub App of its own.

/** What an App may do, chosen when its account is connected; contribute by default. */
export const CONNECTION_LEVELS = ["read", "contribute", "full"] as const;
export type ConnectionLevel = (typeof CONNECTION_LEVELS)[number];
export const DEFAULT_CONNECTION_LEVEL: ConnectionLevel = "contribute";

export const CONNECTION_KINDS = ["organization", "user"] as const;
export type ConnectionKind = (typeof CONNECTION_KINDS)[number];

/** As last read on GitHub: an unreachable GitHub is no state (GithubConnection.error). */
export const CONNECTION_STATES = ["pending-install", "active", "suspended", "missing", "needs-key"] as const;
export type ConnectionState = (typeof CONNECTION_STATES)[number];

/** A connection, as nebula github connection list --json gives it. */
export interface GithubConnection {
  /** organization for that of the organization of the Protos. */
  id: string;
  account: string;
  account_id: number | null;
  kind: ConnectionKind;
  /** Whether Ansible manages it: neither changed nor disconnected from here. */
  managed: boolean;
  /** null for the organization of the Protos while never read. */
  state: ConnectionState | null;
  level: ConnectionLevel | null;
  create_repositories: boolean;
  app: { id: number | string; slug: string | null };
  permissions: Record<string, string> | null;
  repository_selection: "all" | "selected" | null;
  connected_at: string | null;
  read_at: string | null;
  /** Why the last refresh could not read it: its state is the last known one. */
  error: string | null;
  install_url: string | null;
  settings_url: string | null;
}

export interface GithubConnections {
  connections: GithubConnection[];
}

/** What nebula github connection start --json prints. */
export interface ConnectionStart {
  id: string;
  account: string;
  kind: ConnectionKind;
  /** The address of GitHub the form of the page posts the manifest to. */
  action: string;
  manifest: Record<string, unknown>;
  expires_at: string;
}

/** The body of POST /api/github/connections, besides the password. */
export interface ConnectionRequest {
  account: string;
  kind: ConnectionKind;
  level: ConnectionLevel;
  createRepositories: boolean;
}

/** The page the server renders, whose form alone may post to GitHub: a document of its own, out of the interface. */
export const CONNECT_PAGE = "/github/connect/";
/** Where GitHub comes back to, once an App is made, then once it is installed or changed: pages of the interface. */
export const RETURN_PATH = "/account/github/return";
export const INSTALLED_PATH = "/account/github/installed";
/** What GitHub gives as code and the Observatory as state. */
export const RETURN_VALUE = /^[A-Za-z0-9_-]{1,1000}$/;
