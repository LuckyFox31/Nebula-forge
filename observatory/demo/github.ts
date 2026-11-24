import { type ConnectionKind, type ConnectionLevel, type ConnectionStart, type CreatedProto, type CreationRefusal, type DisconnectedAccount, type Disconnection, type GithubConnection, type GithubConnections, INSTALLED_PATH, isInstalled, NOT_UNINSTALLED_STATUS } from "../shared/github.ts";
import type { GithubLoss, ProtoGithubAccess } from "../shared/protos.ts";
import { DemoError } from "./errors.ts";
import type { DemoProto, DemoState } from "./state.ts";

// The GitHub connections of the demo mode (ADR 0035): what nebula github connection does, GitHub being faked by the demo
// server itself, which "creates" the App at DEMO_GITHUB and comes back.

/** Where the form of a connection posts, in place of GitHub: the demo server answers it (demo/main.ts). */
export const DEMO_GITHUB = "/github/demo";
/** Where the owner installs an App, in place of GitHub: the demo server installs it at once, and comes back. */
export const DEMO_INSTALL = "/github/demo/install";

const READ = { contents: "read", issues: "read", metadata: "read", pull_requests: "read" };
const CONTRIBUTE = { contents: "write", issues: "write", metadata: "read", pull_requests: "write" };

function connection(fields: Pick<GithubConnection, "id" | "account" | "account_id" | "kind" | "state"> & Partial<GithubConnection>): GithubConnection {
  const slug = `nebula-${fields.account}-${fields.id.slice(0, 6)}`;
  const installed = fields.state === "active" || fields.state === "suspended";
  return {
    managed: false,
    level: "contribute",
    create_repositories: false,
    creation_refusal: null,
    app: { id: 700 + (fields.account_id ?? 0), slug },
    permissions: fields.state === "pending-install" ? null : CONTRIBUTE,
    repository_selection: fields.state === "pending-install" ? null : "selected",
    protos: [],
    connected_at: "2026-11-20T09:00:00Z",
    read_at: fields.state === "pending-install" ? null : "2026-11-23T09:00:00Z",
    error: null,
    // No real page of GitHub opens from the demo.
    install_url: `${DEMO_INSTALL}?id=${fields.id}`,
    manage_url: installed ? INSTALLED_PATH : null,
    settings_url: INSTALLED_PATH,
    permissions_url: INSTALLED_PATH,
    delete_url: INSTALLED_PATH,
    ...fields,
  };
}

const UNREACHABLE = "GitHub does not answer GET /app/installations?per_page=100: timed out";

/** The organization of the Protos, then a connection of each state, one open to every repository and one GitHub cannot be read for. */
export function seedConnections(): GithubConnection[] {
  return [
    connection({ id: "organization", account: "nebula-protos", account_id: 40, kind: "organization", state: "active", managed: true, level: null, app: { id: 123456, slug: null }, connected_at: null, install_url: null, manage_url: null, settings_url: null, permissions_url: null, delete_url: null, permissions: { ...CONTRIBUTE, administration: "write", workflows: "write" }, repository_selection: "all" }),
    connection({ id: "3f2a9c1d0e8b", account: "acme-studio", account_id: 41, kind: "organization", state: "active", create_repositories: true, permissions: { ...CONTRIBUTE, administration: "write" } }),
    connection({ id: "5d4c3b2a1908", account: "octocat", account_id: 42, kind: "user", state: "suspended", level: "read", permissions: READ }),
    connection({ id: "1b2c3d4e5f60", account: "design-lab", account_id: 44, kind: "organization", state: "active", create_repositories: true, permissions: { ...CONTRIBUTE, administration: "write" }, repository_selection: "all", error: UNREACHABLE }),
    connection({ id: "6f7081920a1b", account: "field-notes", account_id: 48, kind: "organization", state: "active" }),
    connection({ id: "2c3d4e5f6071", account: "old-client", account_id: 45, kind: "organization", state: "missing" }),
    connection({ id: "4e5f60718293", account: "restored-org", account_id: 46, kind: "organization", state: "needs-key" }),
    connection({ id: "9a8b7c6d5e4f", account: "side-project", account_id: 43, kind: "organization", state: "pending-install", level: "full" }),
  ];
}

const connections = (state: DemoState) => (state.connections ??= seedConnections());

/** An account disconnected, on which a Proto depends. */
export function seedDisconnected(): DisconnectedAccount[] {
  return [gone(connection({ id: "6f5e4d3c2b1a", account: "former-client", account_id: 47, kind: "organization", state: "active" }), ["notes"], Date.parse("2026-11-22T09:00:00Z"))];
}

const disconnected = (state: DemoState) => (state.disconnected ??= seedDisconnected());

function gone(each: GithubConnection, protos: string[], now: number): DisconnectedAccount {
  const { id, account, kind, level, create_repositories } = each;
  return {
    id, account, account_id: each.account_id!, kind, level: level!, create_repositories,
    app: { id: Number(each.app.id), slug: each.app.slug! },
    disconnected_at: new Date(now).toISOString(),
    uninstalled: true,
    protos,
    settings_url: INSTALLED_PATH,
    delete_url: INSTALLED_PATH,
  };
}

/** Disconnects an account: in the demo, GitHub cannot be told of one it cannot be read for, nor of one without a key. */
export function disconnectAccount(state: DemoState, id: string, forget: boolean, now: number): Disconnection {
  const found = listConnections(state).connections.find((each) => each.id === id);
  if (!found) throw new DemoError(`no connection '${id}': see nebula github connection list`);
  if (found.managed) throw new DemoError("the connection of the organization of the Protos is managed by Ansible: it is never disconnected, nor changed from here (scripts/wizard-github.sh)");
  const why = found.state === "needs-key" ? `nebula has no key of the GitHub App of ${found.account}, without which it uninstalls nothing` : found.error;
  if (why && !forget) {
    throw new DemoError(`nothing was erased, the GitHub App of ${found.account} could not be uninstalled: ${why}. Try again, or forget it (--forget): its App then stays installed on GitHub, until you uninstall it there`, NOT_UNINSTALLED_STATUS);
  }
  const entry = { ...gone(found, found.protos, now), uninstalled: why === null };
  state.connections = connections(state).filter((each) => each.id !== id);
  disconnected(state).push(entry);
  return { ...entry, error: why };
}

function lost(state: DemoState, id: string): DisconnectedAccount | GithubConnection {
  const found = disconnected(state).find((each) => each.id === id) ?? connections(state).find((each) => each.id === id && each.state === "needs-key");
  if (!found) throw new DemoError(`no connection '${id}' waits to be connected again`);
  return found;
}

/** Puts an account back as connected, under the id it had. */
function connectAgain(state: DemoState, made: GithubConnection): GithubConnection {
  state.disconnected = disconnected(state).filter((each) => each.id !== made.id);
  state.connections = [...connections(state).filter((each) => each.id !== made.id), made];
  return made;
}

/** A new key of the same App: in the demo, anything that looks like one. */
export function reconnectWithKey(state: DemoState, id: string, key: string, now: number): GithubConnection {
  const { account, account_id, kind, level, create_repositories } = lost(state, id);
  if (!/^-----BEGIN (RSA )?PRIVATE KEY-----/.test(key.trim())) throw new DemoError("this is no private key of a GitHub App: give the whole .pem file GitHub made, from its BEGIN line to its END line");
  const installed = connections(state).some((each) => each.id === id);
  return connectAgain(state, connection({ id, account, account_id, kind, level, create_repositories, state: installed ? "active" : "pending-install", read_at: new Date(now).toISOString() }));
}

export function reconnectAccount(state: DemoState, id: string, level: ConnectionLevel, createRepositories: boolean, now: number): ConnectionStart {
  const { account, kind } = lost(state, id);
  return keepStart(state, account, kind, level, createRepositories, now, id);
}

export function listConnections(state: DemoState): GithubConnections {
  const ownedBy = ({ id, account }: GithubConnection) =>
    state.protos.filter((proto) => proto.github_access?.connection === id || proto.github?.startsWith(`https://github.com/${account}/`)).map((proto) => proto.name);
  return {
    connections: connections(state).map((each) => ({ ...each, creation_refusal: creationRefusal(each), protos: ownedBy(each) })),
    disconnected: disconnected(state).filter((each) => each.protos.length > 0),
  };
}

const LOSSES: Partial<Record<NonNullable<GithubConnection["state"]>, [GithubLoss, string]>> = {
  "needs-key": ["needs-key", "nebula has no key of the GitHub App of {account} that GitHub accepts: the account must be reconnected"],
  missing: ["missing", "the GitHub App of {account} is no longer installed on it"],
  "pending-install": ["missing", "the GitHub App of {account} is no longer installed on it"],
  suspended: ["suspended", "the GitHub App of {account} is suspended on GitHub"],
};

/** The access of a Proto to its repository: that of its connection when it is lost, else its own. */
export function githubAccess(state: DemoState, { github_access: access }: DemoProto): ProtoGithubAccess | null {
  if (!access) return null;
  const lost = ([cause, reason]: [GithubLoss, string]): ProtoGithubAccess => ({ ...access, state: "lost", cause, reason: reason.replace("{account}", access.account!), since: null });
  if (disconnected(state).some((each) => each.id === access.connection)) return lost(["disconnected", "{account} is disconnected: the account must be connected again"]);
  const found = connections(state).find((each) => each.id === access.connection);
  const loss = found?.state && LOSSES[found.state];
  return loss ? lost(loss) : access;
}

/** Why no Proto can be created in an account, as the real CLI tells. */
function creationRefusal(each: GithubConnection): CreationRefusal | null {
  if (each.managed) return null;
  if (each.kind === "user") return "personal-account";
  if (each.state !== "active") return "unavailable";
  return each.permissions?.administration === "write" ? null : "permission";
}

/**
 * Creates a Proto in an account, with the refusals of the real CLI: one open to chosen repositories only is not given the
 * new one, to show what is then left to do.
 */
export function createInAccount(state: DemoState, proto: string, account: string, create: (repository: string) => void): CreatedProto {
  const found = listConnections(state).connections.find((each) => each.account === account);
  if (!found) throw new DemoError(`'${account}' is no account connected to Nebula: nebula proto accounts lists those a Proto can be created in`);
  if (found.creation_refusal !== null) throw new DemoError(`no Proto can be created in ${account}: its GitHub App may not create repositories`);
  const repository = `${account}/${proto}`;
  create(repository);
  const access_error = found.repository_selection === "all" ? null : `${proto} is created, but the GitHub App of ${account} does not reach its repository ${repository}: grant it on GitHub. Until then, ${proto} cannot push to it nor pull from it`;
  const made = state.protos.find((each) => each.name === proto)!;
  const cause = access_error ? "repository" : null;
  made.github_access = { connection: found.id, account, repository, state: cause ? "lost" : "active", cause, reason: access_error, since: cause && new Date().toISOString(), read_at: found.read_at, error: null, origin_outdated: false };
  return { proto, account, repository, access_error };
}

/** Reads the connections again: in the demo, what GitHub cannot be read for stays so. */
export function refreshConnections(state: DemoState, now: number): GithubConnections {
  for (const each of connections(state)) if (each.error === null) each.read_at = new Date(now).toISOString();
  return listConnections(state);
}

/** What the owner does on GitHub: installs the App of a connection, on repositories of its choice. */
export function installConnection(state: DemoState, id: string) {
  const found = connections(state).find((each) => each.id === id);
  if (!found || isInstalled(found)) return;
  Object.assign(found, { state: "active", permissions: found.level === "read" ? READ : CONTRIBUTE, repository_selection: "selected", manage_url: INSTALLED_PATH });
}

export function startConnection(state: DemoState, account: string, kind: ConnectionKind, level: ConnectionLevel, createRepositories: boolean, now: number): ConnectionStart {
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$/.test(account)) throw new DemoError(`'${account}' is not the name of an account of GitHub`);
  if (createRepositories && kind === "user") throw new DemoError("GitHub lets an App create repositories in an organization only: for a personal account, create the repository on GitHub, then give the App access to it");
  refuseConnected(state, account);
  return keepStart(state, account, kind, level, createRepositories, now, disconnected(state).find((each) => each.account === account)?.id);
}

function keepStart(state: DemoState, account: string, kind: ConnectionKind, level: ConnectionLevel, createRepositories: boolean, now: number, again?: string): ConnectionStart {
  const id = now.toString(16).padStart(12, "0").slice(-12);
  state.connectionStarts = { ...state.connectionStarts, [id]: { account, kind, level, createRepositories, again } };
  return { id, account, kind, action: DEMO_GITHUB, manifest: { name: `nebula-${account}`, public: false }, expires_at: new Date(now + 60 * 60 * 1000).toISOString() };
}

export function completeConnection(state: DemoState, id: string, code: string, now: number): GithubConnection {
  const start = state.connectionStarts?.[id];
  if (!start || code === "") throw new DemoError(`no start ${id} waits for GitHub: it was completed, replaced, or is more than an hour old; start again, and if GitHub made an App, delete it there, its key is lost`);
  delete state.connectionStarts![id];
  if (start.again !== undefined) {
    const { account, account_id, kind } = lost(state, start.again);
    return connectAgain(state, connection({ id: start.again, account, account_id, kind, state: "pending-install", level: start.level, create_repositories: start.createRepositories, connected_at: new Date(now).toISOString() }));
  }
  refuseConnected(state, start.account);
  const made = connection({ id, account: start.account, account_id: connections(state).length + 50, kind: start.kind, state: "pending-install", level: start.level, create_repositories: start.createRepositories, connected_at: new Date(now).toISOString() });
  connections(state).push(made);
  return made;
}

function refuseConnected(state: DemoState, account: string) {
  const known = connections(state).find((each) => each.account.toLowerCase() === account.toLowerCase());
  if (known?.managed) throw new DemoError(`${known.account} is the organization of the Protos: it is connected already, by the GitHub App Ansible manages`);
  if (known) throw new DemoError(`${known.account} is already connected (${known.id})`);
}
