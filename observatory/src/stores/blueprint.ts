import { defineStore } from "pinia";
import { ref } from "vue";
import { actionKey } from "../../shared/activity";
import { blueprintPath, type ProtoBlueprint } from "../../shared/blueprint";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";
import type { SaveOutcome } from "@/stores/claude-config";

// The Blueprint of each Proto (ADR 0033), its nebula.blueprint.yml, as the nebula CLI reads and checks it: read when
// the Variables tab opens, and again after an export, which expects the Blueprint as it was read.
export const useBlueprintStore = defineStore("blueprint", () => {
  // Absent until first read.
  const blueprints = ref<Record<string, ProtoBlueprint>>({});
  const errors = ref<Record<string, string>>({});
  const actions = useActionsStore();

  /** The Blueprint of a Proto; null until first read. */
  function blueprint(proto: string): ProtoBlueprint | null {
    return blueprints.value[proto] ?? null;
  }

  function error(proto: string): string {
    return errors.value[proto] ?? "";
  }

  async function load(proto: string) {
    try {
      blueprints.value[proto] = (await api<{ blueprint: ProtoBlueprint }>(blueprintPath(proto))).blueprint;
      errors.value[proto] = "";
    } catch (caught) {
      errors.value[proto] = errorMessage(caught);
    }
  }

  /**
   * Writes the Blueprint of the Proto from its state, over the Blueprint as it was read; reads it again once done.
   * Tells whether it succeeded, or was refused because it changed since it was read, by the session maybe.
   */
  async function exportBlueprint(proto: string): Promise<SaveOutcome> {
    const read = blueprint(proto);
    if (read === null) return "failed";
    if (await actions.run(proto, "blueprint-export", null, { expect: read.sha256 })) {
      await load(proto);
      return "succeeded";
    }
    return actions.states[actionKey({ action: "blueprint-export", proto, service: null })]?.changed ? "changed" : "failed";
  }

  return { blueprint, error, load, exportBlueprint };
});
