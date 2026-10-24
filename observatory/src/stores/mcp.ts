import { defineStore } from "pinia";
import { ref } from "vue";
import { actionKey, type McpAction } from "../../shared/activity";
import { type McpConfig, type McpServerConfig, type McpTokens, mcpPath } from "../../shared/mcp";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";
import type { SaveOutcome } from "@/stores/claude-config";

/** The key of a level in the store: "" for the global servers, else the name of the Proto. */
function levelKey(proto: string | null): string {
  return proto ?? "";
}

// The MCP servers of each level, global (no Proto) or of a Proto, as the nebula CLI reads them: never a
// token, only whether each one is there. Read when its tab opens, and again after each change, which
// expects the servers as they were read.
export const useMcpStore = defineStore("mcp", () => {
  // Absent until first read.
  const configs = ref<Record<string, McpConfig>>({});
  const errors = ref<Record<string, string>>({});
  const loadings = ref<Record<string, boolean>>({});
  const actions = useActionsStore();

  /** The servers of a level; null until first read. */
  function config(proto: string | null): McpConfig | null {
    return configs.value[levelKey(proto)] ?? null;
  }

  function error(proto: string | null): string {
    return errors.value[levelKey(proto)] ?? "";
  }

  async function load(proto: string | null) {
    const key = levelKey(proto);
    loadings.value[key] = true;
    try {
      configs.value[key] = (await api<{ mcp: McpConfig }>(mcpPath(proto))).mcp;
      errors.value[key] = "";
    } catch (caught) {
      errors.value[key] = errorMessage(caught);
    }
    loadings.value[key] = false;
  }

  /** Reads a level never read nor being read: the counts of a page, beside the panel that reads it itself. */
  function ensure(proto: string | null) {
    const key = levelKey(proto);
    if (!(key in configs.value) && !loadings.value[key]) void load(proto);
  }

  /**
   * Adds, edits or removes (server null) a server of the level, over the servers as they were read, with
   * its tokens; reads the level again once done. Tells whether it succeeded, or was refused because the
   * servers changed since they were read: the form then keeps what was typed, and offers to read them again.
   */
  async function change(proto: string | null, action: McpAction, name: string, server: McpServerConfig | null, tokens: McpTokens = {}): Promise<SaveOutcome> {
    const read = config(proto);
    if (read === null) return "failed";
    const body = server === null ? { expect: read.sha256 } : { expect: read.sha256, server, tokens };
    if (await actions.runOnMcp({ action, proto, mcp: name }, body)) {
      await load(proto);
      return "succeeded";
    }
    return actions.states[actionKey({ action, proto, service: null })]?.changed ? "changed" : "failed";
  }

  return { config, error, load, ensure, change };
});
