import { defineStore } from "pinia";
import { ref } from "vue";
import { type ActionTarget, type ActivityAction, LIFECYCLE_ACTIONS, sessionAction } from "../../shared/activity";
import { api, errorMessage } from "@/lib/api";
import { actionDone, actionPending } from "@/lib/activity";

/** Where an action on a Proto stands: running, then succeeded or failed with the message of the CLI. */
export interface ActionState {
  target: ActionTarget;
  status: "running" | "succeeded" | "failed";
  message: string;
}

// The actions on the Protos, one at a time per Proto: kept here, and not in a page, so that the
// outcome stays shown when the page is left and opened again.
export const useActionsStore = defineStore("actions", () => {
  const states = ref<Record<string, ActionState>>({});
  // The last creation or deletion of a Proto: shown on the overview, where a deleted Proto has no card.
  const lifecycle = ref<ActionState | null>(null);

  function running(proto: string): boolean {
    return states.value[proto]?.status === "running";
  }

  /**
   * Runs an action on a Proto, a single service of it or its Claude session (the Nursery's too), with
   * the body of its form if any; a second one waits for the first. Tells whether it succeeded.
   */
  async function run(
    proto: string,
    action: ActivityAction,
    service: string | null = null,
    body?: unknown,
  ): Promise<boolean> {
    if (running(proto)) return false;
    const target = { action, proto, service };
    set(target, "running", actionPending(target));
    try {
      await api(actionPath(target), { method: "POST", body });
      set(target, "succeeded", actionDone(target));
      return true;
    } catch (error) {
      set(target, "failed", errorMessage(error));
      return false;
    }
  }

  function set(target: ActionTarget, status: ActionState["status"], message: string) {
    states.value[target.proto] = { target, status, message };
    if ((LIFECYCLE_ACTIONS as readonly string[]).includes(target.action)) lifecycle.value = states.value[target.proto]!;
  }

  return { states, lifecycle, running, run };
});

/** The route of an action in the API. */
function actionPath({ action, proto, service }: ActionTarget): string {
  const name = encodeURIComponent(proto);
  const verb = sessionAction(action);
  if (verb) return `/sessions/${name}/${verb}`;
  if (action === "create") return "/protos";
  if (action === "delete" || action === "delete-with-volumes") return `/protos/${name}/delete`;
  return service ? `/protos/${name}/services/${encodeURIComponent(service)}/${action}` : `/protos/${name}/${action}`;
}
