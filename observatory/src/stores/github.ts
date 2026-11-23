import { defineStore } from "pinia";
import { ref } from "vue";
import type { ConnectionRequest, GithubConnection, GithubConnections } from "../../shared/github";
import { api, errorMessage } from "@/lib/api";

// The GitHub connections (ADR 0035): as the CLI last read them, or read again on GitHub.
export const useGithubStore = defineStore("github", () => {
  const connections = ref<GithubConnection[] | null>(null);
  const error = ref("");
  const refreshing = ref(false);

  async function read(request: Promise<GithubConnections>) {
    try {
      connections.value = (await request).connections;
      error.value = "";
    } catch (caught) {
      error.value = errorMessage(caught);
    }
  }

  const load = () => read(api<GithubConnections>("/github/connections"));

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

  return { connections, error, refreshing, load, refresh, open, start, complete };
});
