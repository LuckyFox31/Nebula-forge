import { defineStore } from "pinia";
import { ref } from "vue";
import type { PluginAction } from "../../shared/activity";
import { marketplaceLabel, type PluginConfig, pluginsPath } from "../../shared/plugins";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";

/** The key of a level in the store: "" for the global plugins, else the name of the Proto. */
function levelKey(proto: string | null): string {
  return proto ?? "";
}

// The marketplaces and plugins of each level, global (no Proto) or of a Proto, as the nebula CLI reads them
// through claude plugin: read when their tab opens, and again after each of their actions.
export const usePluginsStore = defineStore("plugins", () => {
  // Absent until first read.
  const configs = ref<Record<string, PluginConfig>>({});
  const errors = ref<Record<string, string>>({});
  const loadings = ref<Record<string, boolean>>({});
  const actions = useActionsStore();

  /** The plugins of a level; null until first read. */
  function config(proto: string | null): PluginConfig | null {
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
      configs.value[key] = (await api<{ plugins: PluginConfig }>(pluginsPath(proto))).plugins;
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

  /** Adds a marketplace to a level, maybe pinned on a ref, then reads the level again. Tells whether it succeeded. */
  async function addMarketplace(proto: string | null, address: string, ref: string | null): Promise<boolean> {
    const succeeded = await actions.runOnPlugins({ action: "config-marketplace-add", proto, marketplace: marketplaceLabel(address, ref) }, { address, ref });
    await load(proto);
    return succeeded;
  }

  /** Removes a marketplace, or acts on a plugin, of a level, then reads the level again. Tells whether it succeeded. */
  async function act(proto: string | null, action: Exclude<PluginAction, "config-marketplace-add">, name: string): Promise<boolean> {
    const target = action === "config-marketplace-remove" ? { action, proto, marketplace: name } : { action, proto, plugin: name };
    const succeeded = await actions.runOnPlugins(target);
    await load(proto);
    return succeeded;
  }

  return { config, error, loading, load, ensure, addMarketplace, act };
});
