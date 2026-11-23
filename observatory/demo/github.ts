import type { ConnectionKind, ConnectionLevel, ConnectionStart, GithubConnection, GithubConnections } from "../shared/github.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The GitHub connections of the demo mode (ADR 0035): what nebula github connection does, GitHub being faked by the demo
// server itself, which "creates" the App at DEMO_GITHUB and comes back.

/** Where the form of a connection posts, in place of GitHub: the demo server answers it (demo/main.ts). */
export const DEMO_GITHUB = "/github/demo";

const READ = { contents: "read", issues: "read", metadata: "read", pull_requests: "read" };
const CONTRIBUTE = { contents: "write", issues: "write", metadata: "read", pull_requests: "write" };

function connection(fields: Pick<GithubConnection, "id" | "account" | "account_id" | "kind" | "state"> & Partial<GithubConnection>): GithubConnection {
  const slug = `nebula-${fields.account}-${fields.id.slice(0, 6)}`;
  const owner = fields.kind === "organization" ? `organizations/${fields.account}/` : "";
  return {
    managed: false,
    level: "contribute",
    create_repositories: false,
    app: { id: 700 + (fields.account_id ?? 0), slug },
    permissions: fields.state === "pending-install" ? null : CONTRIBUTE,
    repository_selection: fields.state === "pending-install" ? null : "selected",
    connected_at: "2026-11-20T09:00:00Z",
    read_at: fields.state === "pending-install" ? null : "2026-11-23T09:00:00Z",
    error: null,
    // No real page of GitHub opens from the demo: the App seems installed at once.
    install_url: "/account/github/installed",
    settings_url: `https://github.com/${owner}settings/apps/${slug}`,
    ...fields,
  };
}

/** The organization of the Protos, an organization connected, a personal account suspended, one interrupted before its installation. */
export function seedConnections(): GithubConnection[] {
  return [
    connection({ id: "organization", account: "nebula-protos", account_id: 40, kind: "organization", state: "active", managed: true, level: null, app: { id: 123456, slug: null }, connected_at: null, install_url: null, settings_url: null, repository_selection: "all" }),
    connection({ id: "3f2a9c1d0e8b", account: "acme-studio", account_id: 41, kind: "organization", state: "active", create_repositories: true }),
    connection({ id: "5d4c3b2a1908", account: "octocat", account_id: 42, kind: "user", state: "suspended", level: "read", permissions: READ }),
    connection({ id: "9a8b7c6d5e4f", account: "side-project", account_id: 43, kind: "organization", state: "pending-install", level: "full" }),
  ];
}

const connections = (state: DemoState) => (state.connections ??= seedConnections());

export function listConnections(state: DemoState): GithubConnections {
  return { connections: connections(state) };
}

/** Reads the connections again: in the demo, an App that waits to be installed is, from then on. */
export function refreshConnections(state: DemoState, now: number): GithubConnections {
  for (const each of connections(state)) {
    each.read_at = new Date(now).toISOString();
    if (each.state !== "pending-install") continue;
    Object.assign(each, { state: "active", permissions: each.level === "read" ? READ : CONTRIBUTE, repository_selection: "selected" });
  }
  return listConnections(state);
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
