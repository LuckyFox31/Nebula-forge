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

/** Why no Proto can be created in an account, as last read on GitHub. */
export const CREATION_REFUSALS = ["personal-account", "unavailable", "permission"] as const;
export type CreationRefusal = (typeof CREATION_REFUSALS)[number];

/** A connection, as nebula github connection list --json gives it. */
export interface GithubConnection {
  /** organization for that of the organization of the Protos. */
  id: string;
  account: string;
  account_id: number | null;
  kind: ConnectionKind;
  /**
   * Whether it is the organization of the Protos, the home of their repositories (ADR 0038): a single one, never
   * disconnected. Its App is that of the settings of nebula on an installation of before the Forge (app.slug null).
   */
  managed: boolean;
  /** null for the organization of the Protos while never read. */
  state: ConnectionState | null;
  level: ConnectionLevel | null;
  create_repositories: boolean;
  /** Why no Proto can be created in it; null when one can be, always so in the organization of the Protos. */
  creation_refusal: CreationRefusal | null;
  app: { id: number | string; slug: string | null };
  /** Those its installation really has, as last read. */
  permissions: Record<string, string> | null;
  repository_selection: "all" | "selected" | null;
  connected_at: string | null;
  read_at: string | null;
  /** Why the last refresh could not read it: its state is the last known one. */
  error: string | null;
  /** The Protos linked to one of its repositories. */
  protos: string[];
  install_url: string | null;
  /** Its installation: its repositories, and the changes of permissions to approve; null when not installed. */
  manage_url: string | null;
  settings_url: string | null;
  /** The permissions of its App; GitHub then asks to approve a change on its installation. */
  permissions_url: string | null;
  /** Where its App is deleted, by its owner alone; null when managed. */
  delete_url: string | null;
}

/** An account disconnected on which a Proto depends: connected again, its Protos find their links. */
export interface DisconnectedAccount {
  id: string;
  account: string;
  account_id: number;
  kind: ConnectionKind;
  level: ConnectionLevel;
  create_repositories: boolean;
  app: { id: number; slug: string };
  disconnected_at: string | null;
  /** false when it was forgotten: its App may still be installed on GitHub. */
  uninstalled: boolean;
  protos: string[];
  settings_url: string;
  delete_url: string;
}

/** What nebula github connection disconnect --json prints; error: why its App, forgotten, could not be uninstalled. */
export interface Disconnection extends DisconnectedAccount {
  error: string | null;
}

/** An account to connect again: its key is lost, or it is disconnected. */
export type LostAccount = GithubConnection | DisconnectedAccount;

/** The exit status of nebula github connection disconnect when it erased nothing, its App not uninstalled. */
export const NOT_UNINSTALLED_STATUS = 10;

/** The body of POST /api/github/connections/:id/reconnect, besides the password: a new key of its App, or a new App. */
export type ReconnectRequest = { key: string } | { level: ConnectionLevel; createRepositories: boolean };

/** What it answers: the connection, by a key; the page its new App starts from, otherwise. */
export interface Reconnection {
  connection?: GithubConnection;
  page?: string;
}

/** The permissions Nebula asks for, in the order they are shown; GitHub may name others. */
export const CONNECTION_PERMISSIONS = ["contents", "pull_requests", "issues", "workflows", "administration", "metadata"] as const;

/** Whether its App is on its account now: its permissions and its repositories are those it really has. */
export const isInstalled = (connection: GithubConnection) => connection.state === "active" || connection.state === "suspended";

/** Whether it is open to every repository of its account, to point out; the organization of the Protos is, on purpose. */
export const opensEveryRepository = (connection: GithubConnection) =>
  !connection.managed && isInstalled(connection) && connection.repository_selection === "all";

/** Its permissions as shown: those Nebula knows first, then the others by name. */
export function sortedPermissions(connection: GithubConnection): [string, string][] {
  const known = CONNECTION_PERMISSIONS as readonly string[];
  const rank = (name: string) => (known.includes(name) ? known.indexOf(name) : known.length);
  return Object.entries(connection.permissions ?? {}).sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b));
}

export interface GithubConnections {
  connections: GithubConnection[];
  /** Absent from a CLI of before. */
  disconnected?: DisconnectedAccount[];
}

/** What nebula proto create --json prints. */
export interface CreatedProto {
  proto: string;
  /** null for a local Proto. */
  account: string | null;
  repository: string | null;
  /** Why its access to its new repository is missing, or could not be checked; the Proto exists all the same. */
  access_error: string | null;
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
  /** As the organization of the Protos (ADR 0038): a single one, never disconnected, the home of their repositories. */
  organization?: boolean;
}

/** The page the server renders, whose form alone may post to GitHub: a document of its own, out of the interface. */
export const CONNECT_PAGE = "/github/connect/";
/** Where GitHub comes back to, once an App is made, then once it is installed or changed: pages of the interface. */
export const RETURN_PATH = "/account/github/return";
export const INSTALLED_PATH = "/account/github/installed";
/** What GitHub gives as code and the Observatory as state. */
export const RETURN_VALUE = /^[A-Za-z0-9_-]{1,1000}$/;
