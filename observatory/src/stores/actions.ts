import { defineStore } from "pinia";
import { ref } from "vue";
import { type ActionTarget, type ActivityAction, DISK_ACTIONS, isDeletion, LIFECYCLE_ACTIONS, sessionAction } from "../../shared/activity";
import { api, errorMessage } from "@/lib/api";
import { actionDone, actionPending } from "@/lib/activity";

/** The actions on the disk of Docker, on no Proto. */
export type DiskAction = (typeof DISK_ACTIONS)[number];

// The key of the actions on the disk of Docker: never the name of a Proto, which has no colon.
export const DOCKER_DISK = ":docker";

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

  /** Whether an action runs on the Proto, or on the disk of Docker (DOCKER_DISK). */
  function running(proto: string): boolean {
    return states.value[proto]?.status === "running";
  }

  /**
   * Runs an action on a Proto, a single service of it or its Claude session (the Nursery's too), with
   * the body of its form if any; a second one waits for the first. Tells whether it succeeded.
   */
  function run(proto: string, action: ActivityAction, service: string | null = null, body?: unknown): Promise<boolean> {
    return start({ action, proto, service }, body);
  }

  /**
   * Runs an action on the disk of Docker, on the volumes it deletes if any, with the body of its
   * form; one at a time. Tells whether it succeeded.
   */
  function runOnDisk(action: DiskAction, volumes: string[] = [], body?: unknown): Promise<boolean> {
    return start({ action, proto: null, service: null, ...(volumes.length ? { volumes } : {}) }, body);
  }

  async function start(target: ActionTarget, body?: unknown): Promise<boolean> {
    if (running(key(target))) return false;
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
    states.value[key(target)] = { target, status, message };
    if ((LIFECYCLE_ACTIONS as readonly string[]).includes(target.action)) lifecycle.value = states.value[key(target)]!;
  }

  return { states, lifecycle, running, run, runOnDisk };
});

function key(target: ActionTarget): string {
  return target.proto ?? DOCKER_DISK;
}

/** The route of an action in the API. */
function actionPath({ action, proto, service, volumes = [] }: ActionTarget): string {
  if (action === "docker-clean") return "/docker/clean";
  if (action === "volume-delete") return `/volumes/${encodeURIComponent(volumes[0]!)}/delete`;
  if (action === "volume-prune") return "/volumes/prune";
  const name = encodeURIComponent(proto!);
  const verb = sessionAction(action);
  if (verb) return `/sessions/${name}/${verb}`;
  if (action === "create") return "/protos";
  if (isDeletion(action)) return `/protos/${name}/delete`;
  return service ? `/protos/${name}/services/${encodeURIComponent(service)}/${action}` : `/protos/${name}/${action}`;
}
