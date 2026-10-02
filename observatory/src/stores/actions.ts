import { defineStore } from "pinia";
import { ref } from "vue";
import type { ActivityAction } from "../../shared/activity";
import { api, errorMessage } from "@/lib/api";
import { actionDone, actionPending, type ActionTarget } from "@/lib/activity";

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

  function running(proto: string): boolean {
    return states.value[proto]?.status === "running";
  }

  /** Runs an action on a Proto, or a single service of it; a second one waits for the first. */
  async function run(proto: string, action: ActivityAction, service: string | null = null) {
    if (running(proto)) return;
    const target = { action, proto, service };
    states.value[proto] = { target, status: "running", message: actionPending(target) };
    const path = service
      ? `/protos/${encodeURIComponent(proto)}/services/${encodeURIComponent(service)}/${action}`
      : `/protos/${encodeURIComponent(proto)}/${action}`;
    try {
      await api(path, { method: "POST" });
      states.value[proto] = { target, status: "succeeded", message: actionDone(target) };
    } catch (error) {
      states.value[proto] = { target, status: "failed", message: errorMessage(error) };
    }
  }

  return { states, running, run };
});
