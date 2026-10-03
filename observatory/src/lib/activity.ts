import { type ActionTarget, type ActivityAction, isPulsarsSwitch, NURSERY, sessionAction } from "../../shared/activity";

const START = { verb: "Start", doing: "Starting", done: "started" };
const STOP = { verb: "Stop", doing: "Stopping", done: "stopped" };
const RESTART = { verb: "Restart", doing: "Restarting", done: "restarted" };
const DELETE = { verb: "Delete", doing: "Deleting", done: "deleted" };
const CREATE = { verb: "Create", doing: "Creating", done: "created" };
const PAUSE = { verb: "Pause", doing: "Pausing", done: "paused" };
const RESUME = { verb: "Resume", doing: "Resuming", done: "resumed" };

const VERBS: Record<ActivityAction, { verb: string; doing: string; done: string }> = {
  start: START,
  stop: STOP,
  restart: RESTART,
  expose: { verb: "Expose", doing: "Exposing", done: "exposed" },
  unexpose: { verb: "Unexpose", doing: "Unexposing", done: "no longer exposed" },
  "session-start": START,
  "session-stop": STOP,
  "session-restart": RESTART,
  create: CREATE,
  delete: DELETE,
  "delete-with-volumes": DELETE,
  "docker-clean": { verb: "Clean", doing: "Cleaning", done: "cleaned" },
  "volume-delete": DELETE,
  "volume-prune": { verb: "Purge", doing: "Purging", done: "purged" },
  "pulsar-create": CREATE,
  "pulsar-edit": { verb: "Edit", doing: "Editing", done: "edited" },
  "pulsar-pause": PAUSE,
  "pulsar-resume": RESUME,
  "pulsar-delete": DELETE,
  // The CLI starts the Pulse, and does not wait for its end.
  "pulsar-run": { verb: "Run", doing: "Starting", done: "started" },
  "pulsars-pause-all": PAUSE,
  "pulsars-resume-all": RESUME,
};

/**
 * What the action is on: "web of shop", "shop", "shop and its volumes", "the Claude session of shop",
 * "the Nursery", "Docker", "the volume shop_db", "the orphan volumes old_db, scratch", "the Pulsar
 * nightly of shop", "all the Pulsars".
 */
function subject({ action, proto, service, volumes = [], pulsar }: ActionTarget): string {
  if (pulsar !== undefined) return `the Pulsar ${pulsar} of ${proto}`;
  if (isPulsarsSwitch(action)) return "all the Pulsars";
  if (action === "docker-clean") return "Docker";
  if (action === "volume-delete") return `the volume ${volumes.join(", ")}`;
  if (action === "volume-prune") return `the orphan volume${volumes.length === 1 ? "" : "s"} ${volumes.join(", ")}`;
  if (sessionAction(action)) {
    return proto === NURSERY ? "the Nursery" : `the Claude session of ${proto}`;
  }
  if (action === "delete-with-volumes") return `${proto} and its volumes`;
  return service ? `${service} of ${proto}` : (proto ?? "");
}

/** The action, as Activity lists it: "Restart web of shop". */
export function actionLabel(target: ActionTarget): string {
  return `${VERBS[target.action].verb} ${subject(target)}`;
}

/** While it runs: "Restarting web of shop…". */
export function actionPending(target: ActionTarget): string {
  return `${VERBS[target.action].doing} ${subject(target)}…`;
}

/** Once it succeeded: "web of shop restarted.", "The Nursery restarted.", "All the Pulsars paused.". */
export function actionDone(target: ActionTarget): string {
  const text = subject(target);
  return `${text.replace(/^(the|all) /, (word) => word[0]!.toUpperCase() + word.slice(1))} ${VERBS[target.action].done}.`;
}
