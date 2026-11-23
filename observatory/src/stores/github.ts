import { defineStore } from "pinia";
import { ref } from "vue";
import type { ConnectionRequest, DisconnectedAccount, Disconnection, GithubConnection, GithubConnections, Reconnection, ReconnectRequest } from "../../shared/github";
import { api, errorMessage } from "@/lib/api";

// The GitHub connections (ADR 0035): as the CLI last read them, or read again on GitHub.
export const useGithubStore = defineStore("github", () => {
  const connections = ref<GithubConnection[] | null>(null);
  const disconnected = ref<DisconnectedAccount[]>([]);
  const error = ref("");
  const refreshing = ref(false);

  // Only the answer to the last reading counts: an older one may come back after it.
  let last = 0;
  async function read(request: Promise<GithubConnections>) {
    const current = ++last;
    try {
      const read = await request;
      if (current !== last) return;
      connections.value = read.connections;
      disconnected.value = read.disconnected ?? [];
      error.value = "";
    } catch (caught) {
      if (current === last) error.value = errorMessage(caught);
    }
  }

  const load = () => read(api<GithubConnections>("/github/connections"));

  /** For the Inbox: a reading on GitHub under way, which gives a newer state, is left alone. */
  async function poll() {
    if (!refreshing.value) await load();
  }

  async function refresh() {
    refreshing.value = true;
    await read(api<GithubConnections>("/github/connections/refresh", { method: "POST" }));
    refreshing.value = false;
  }

  /** What a page that shows them opens with: the last known state at once, then that of GitHub. */
  async function open() {
    await load();
    await refresh();
  }

  /** Starts to connect an account: the page whose form asks GitHub for its App. The password goes to the API once. */
  async function start(request: ConnectionRequest & { password: string }): Promise<string> {
    return (await api<{ page: string }>("/github/connections", { method: "POST", body: request })).page;
  }

  /** Ends it with what GitHub came back with. */
  async function complete(body: { code: string; state: string }): Promise<GithubConnection> {
    return (await api<{ connection: GithubConnection }>("/github/connections/return", { method: "POST", body })).connection;
  }

  /** Disconnects an account, or forgets it when its App cannot be uninstalled. */
  async function disconnect(id: string, body: { password: string; forget: boolean }): Promise<Disconnection> {
    const { disconnection } = await api<{ disconnection: Disconnection }>(`/github/connections/${id}/disconnect`, { method: "POST", body });
    await load();
    return disconnection;
  }

  /** Connects an account again: by a new key of its App, or by a new App, whose page it gives. */
  async function reconnect(id: string, body: ReconnectRequest & { password: string }): Promise<Reconnection> {
    const done = await api<Reconnection>(`/github/connections/${id}/reconnect`, { method: "POST", body });
    if (done.connection) await load();
    return done;
  }

  return { connections, disconnected, error, refreshing, load, poll, refresh, open, start, complete, disconnect, reconnect };
});
