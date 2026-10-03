import { defineStore } from "pinia";
import { ref } from "vue";
import {
  type ActionTarget,
  type ActivityAction,
  actionKey,
  DISK_ACTIONS,
  isDeletion,
  isPulsarsSwitch,
  LIFECYCLE_ACTIONS,
  PULSAR_ACTIVITY_ACTIONS,
  sessionAction,
} from "../../shared/activity";
import { ApiError, api, errorMessage } from "@/lib/api";
import { actionDone, actionPending } from "@/lib/activity";

/** The actions on the disk of Docker, on no Proto. */
export type DiskAction = (typeof DISK_ACTIONS)[number];

/** The actions on the Pulsars: on a single one of a Proto, or on all of them. */
type PulsarActivityAction = (typeof PULSAR_ACTIVITY_ACTIONS)[number];
export type PulsarAction = Exclude<PulsarActivityAction, "pulsars-pause-all" | "pulsars-resume-all">;
export type PulsarsSwitch = Extract<PulsarActivityAction, "pulsars-pause-all" | "pulsars-resume-all">;

/** Where an action on a Proto stands: running, then succeeded or failed with the message of the CLI. */
export interface ActionState {
  target: ActionTarget;
  status: "running" | "succeeded" | "failed";
  message: string;
  /** The field of the form a failure is about, when the API tells it (the form of a Pulsar); null otherwise. */
  field: string | null;
}

// The actions on the Protos, one at a time per Proto: kept here, and not in a page, so that the
// outcome stays shown when the page is left and opened again.
export const useActionsStore = defineStore("actions", () => {
  const states = ref<Record<string, ActionState>>({});
  // The last creation or deletion of a Proto: shown on the overview, where a deleted Proto has no card.
  const lifecycle = ref<ActionState | null>(null);

  /** Whether an action runs on the key of actionKey: a Proto, a Pulsar, the disk of Docker (DOCKER_DISK), all the Pulsars. */
  function running(key: string): boolean {
    return states.value[key]?.status === "running";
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

  /** Runs an action on a Pulsar of a Proto, with the form of the Pulsar for its creation and its edit. */
  function runOnPulsar(proto: string, pulsar: string, action: PulsarAction, body?: unknown): Promise<boolean> {
    return start({ action, proto, service: null, pulsar }, body);
  }

  /** Pauses or resumes all the Pulsars. */
  function runOnAllPulsars(action: PulsarsSwitch): Promise<boolean> {
    return start({ action, proto: null, service: null });
  }

  async function start(target: ActionTarget, body?: unknown): Promise<boolean> {
    if (running(actionKey(target))) return false;
    set(target, "running", actionPending(target));
    try {
      await api(actionPath(target), { method: "POST", body });
      set(target, "succeeded", actionDone(target));
      return true;
    } catch (error) {
      set(target, "failed", errorMessage(error), error instanceof ApiError ? error.field : null);
      return false;
    }
  }

  function set(target: ActionTarget, status: ActionState["status"], message: string, field: string | null = null) {
    states.value[actionKey(target)] = { target, status, message, field };
    if ((LIFECYCLE_ACTIONS as readonly string[]).includes(target.action)) lifecycle.value = states.value[actionKey(target)]!;
  }

  return { states, lifecycle, running, run, runOnDisk, runOnPulsar, runOnAllPulsars };
});


/** The route of an action in the API. */
function actionPath({ action, proto, service, volumes = [], pulsar }: ActionTarget): string {
  if (isPulsarsSwitch(action)) return `/pulsars/${action.slice("pulsars-".length)}`;
  if (action === "pulsar-create") return `/protos/${encodeURIComponent(proto!)}/pulsars`;
  if (pulsar !== undefined) {
    return `/protos/${encodeURIComponent(proto!)}/pulsars/${encodeURIComponent(pulsar)}/${action.slice("pulsar-".length)}`;
  }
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
