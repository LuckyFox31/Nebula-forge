import { type ConnectionKind, type ConnectionLevel, type ConnectionStart, type CreatedProto, type CreationRefusal, type GithubConnection, type GithubConnections, INSTALLED_PATH, isInstalled } from "../shared/github.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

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
    ...fields,
  };
}

const UNREACHABLE = "GitHub does not answer GET /app/installations?per_page=100: timed out";

/** The organization of the Protos, then a connection of each state, one open to every repository and one GitHub cannot be read for. */
export function seedConnections(): GithubConnection[] {
  return [
    connection({ id: "organization", account: "nebula-protos", account_id: 40, kind: "organization", state: "active", managed: true, level: null, app: { id: 123456, slug: null }, connected_at: null, install_url: null, manage_url: null, settings_url: null, permissions_url: null, permissions: { ...CONTRIBUTE, administration: "write", workflows: "write" }, repository_selection: "all" }),
    connection({ id: "3f2a9c1d0e8b", account: "acme-studio", account_id: 41, kind: "organization", state: "active", create_repositories: true, permissions: { ...CONTRIBUTE, administration: "write" } }),
    connection({ id: "5d4c3b2a1908", account: "octocat", account_id: 42, kind: "user", state: "suspended", level: "read", permissions: READ }),
    connection({ id: "1b2c3d4e5f60", account: "design-lab", account_id: 44, kind: "organization", state: "active", create_repositories: true, permissions: { ...CONTRIBUTE, administration: "write" }, repository_selection: "all", error: UNREACHABLE }),
    connection({ id: "6f7081920a1b", account: "field-notes", account_id: 47, kind: "organization", state: "active" }),
    connection({ id: "2c3d4e5f6071", account: "old-client", account_id: 45, kind: "organization", state: "missing" }),
    connection({ id: "4e5f60718293", account: "restored-org", account_id: 46, kind: "organization", state: "needs-key" }),
    connection({ id: "9a8b7c6d5e4f", account: "side-project", account_id: 43, kind: "organization", state: "pending-install", level: "full" }),
  ];
}

const connections = (state: DemoState) => (state.connections ??= seedConnections());

export function listConnections(state: DemoState): GithubConnections {
  const ownedBy = (account: string) => state.protos.filter((proto) => proto.github?.startsWith(`https://github.com/${account}/`)).map((proto) => proto.name);
  return { connections: connections(state).map((each) => ({ ...each, creation_refusal: creationRefusal(each), protos: ownedBy(each.account) })) };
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
  const id = now.toString(16).padStart(12, "0").slice(-12);
  state.connectionStarts = { ...state.connectionStarts, [id]: { account, kind, level, createRepositories } };
  return { id, account, kind, action: DEMO_GITHUB, manifest: { name: `nebula-${account}`, public: false }, expires_at: new Date(now + 60 * 60 * 1000).toISOString() };
}

export function completeConnection(state: DemoState, id: string, code: string, now: number): GithubConnection {
  const start = state.connectionStarts?.[id];
  if (!start || code === "") throw new DemoError(`no start ${id} waits for GitHub: it was completed, replaced, or is more than an hour old; start again, and if GitHub made an App, delete it there, its key is lost`);
  delete state.connectionStarts![id];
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
