import { defineStore } from "pinia";
import { ref } from "vue";
import { actionKey, type EnvAction } from "../../shared/activity";
import { envPath, type ProtoEnv } from "../../shared/env";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";
import type { SaveOutcome } from "@/stores/claude-config";

// The variables of each Proto, its .env, as the nebula CLI reads them: their names, never a value. Read when the tab
// opens, and again after each change, which expects the .env as it was read. A value is revealed one at a time, kept
// by the tab that shows it alone, never here.
export const useEnvStore = defineStore("env", () => {
  // Absent until first read.
  const envs = ref<Record<string, ProtoEnv>>({});
  const errors = ref<Record<string, string>>({});
  const actions = useActionsStore();

  /** The .env of a Proto; null until first read. */
  function env(proto: string): ProtoEnv | null {
    return envs.value[proto] ?? null;
  }

  function error(proto: string): string {
    return errors.value[proto] ?? "";
  }

  async function load(proto: string) {
    try {
      envs.value[proto] = (await api<{ env: ProtoEnv }>(envPath(proto))).env;
      errors.value[proto] = "";
    } catch (caught) {
      errors.value[proto] = errorMessage(caught);
    }
  }

  /** The value of a variable, asked for now: never kept here. */
  async function reveal(proto: string, variable: string): Promise<string> {
    return (await api<{ value: string }>(`${envPath(proto)}/${encodeURIComponent(variable)}/reveal`, { method: "POST" })).value;
  }

  /**
   * Sets (with its value), generates or removes a variable, over the .env as it was read; reads it again once done.
   * Tells whether it succeeded, or was refused because the .env changed since it was read, by the session maybe: the
   * form then keeps what was typed, and offers to read it again.
   */
  async function change(proto: string, action: EnvAction, variable: string, value?: string): Promise<SaveOutcome> {
    const read = env(proto);
    if (read === null) return "failed";
    const body = action === "env-set" ? { expect: read.sha256, value } : { expect: read.sha256 };
    if (await actions.runOnEnv({ action, proto, variable }, body)) {
      await load(proto);
      return "succeeded";
    }
    return actions.states[actionKey({ action, proto, service: null })]?.changed ? "changed" : "failed";
  }

  return { env, error, load, reveal, change };
});
