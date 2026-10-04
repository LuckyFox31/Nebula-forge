import { defineStore } from "pinia";
import { ref } from "vue";
import type { ClaudeConfig } from "../../shared/claude-config";
import { type ConfigAction, actionKey } from "../../shared/activity";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";

/** How a save ended: refused as changed when the file changed since it was read, by Claude or by hand. */
export type SaveOutcome = "succeeded" | "changed" | "failed";

/** The key of a level in the store: "" for the global configuration, else the name of the Proto. */
function levelKey(proto: string | null): string {
  return proto ?? "";
}

function levelPath(proto: string | null): string {
  return proto === null ? "/configurations/global/claude" : `/configurations/protos/${encodeURIComponent(proto)}/claude`;
}

// The configuration of Claude of each level, global (no Proto) or of a Proto, as the nebula CLI reads it:
// read when its tab opens, and again after each save, which expects the file as it was read.
export const useClaudeConfigStore = defineStore("claude-config", () => {
  // Absent until first read.
  const configs = ref<Record<string, ClaudeConfig>>({});
  const errors = ref<Record<string, string>>({});
  const loadings = ref<Record<string, boolean>>({});
  const actions = useActionsStore();

  /** The configuration of a level; null until first read. */
  function config(proto: string | null): ClaudeConfig | null {
    return configs.value[levelKey(proto)] ?? null;
  }

  function error(proto: string | null): string {
    return errors.value[levelKey(proto)] ?? "";
  }

  function loading(proto: string | null): boolean {
    return loadings.value[levelKey(proto)] ?? false;
  }

  async function load(proto: string | null) {
    const key = levelKey(proto);
    loadings.value[key] = true;
    try {
      configs.value[key] = (await api<{ config: ClaudeConfig }>(levelPath(proto))).config;
      errors.value[key] = "";
    } catch (caught) {
      errors.value[key] = errorMessage(caught);
    }
    loadings.value[key] = false;
  }

  /**
   * Saves a file of the level with its new text, over the file as it was read; reads the level again
   * once saved. Tells whether it succeeded, or was refused because the file changed since it was read:
   * the editor then keeps the text, and offers to read the file again.
   */
  async function save(proto: string | null, action: ConfigAction, text: string): Promise<SaveOutcome> {
    const read = config(proto);
    if (read === null) return "failed";
    const expect = action === "config-settings" ? read.settings.sha256 : read.claude_md.sha256;
    if (await actions.runOnConfig({ action, proto }, { text, expect })) {
      await load(proto);
      return "succeeded";
    }
    return actions.states[actionKey({ action, proto, service: null })]?.changed ? "changed" : "failed";
  }

  return { config, error, loading, load, save };
});
