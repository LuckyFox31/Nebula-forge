import { type ActionTarget, type ActivityAction, NURSERY, sessionAction } from "../../shared/activity";

const START = { verb: "Start", doing: "Starting", done: "started" };
const STOP = { verb: "Stop", doing: "Stopping", done: "stopped" };
const RESTART = { verb: "Restart", doing: "Restarting", done: "restarted" };
const DELETE = { verb: "Delete", doing: "Deleting", done: "deleted" };

const VERBS: Record<ActivityAction, { verb: string; doing: string; done: string }> = {
  start: START,
  stop: STOP,
  restart: RESTART,
  expose: { verb: "Expose", doing: "Exposing", done: "exposed" },
  unexpose: { verb: "Unexpose", doing: "Unexposing", done: "no longer exposed" },
  "session-start": START,
  "session-stop": STOP,
  "session-restart": RESTART,
  create: { verb: "Create", doing: "Creating", done: "created" },
  delete: DELETE,
  "delete-with-volumes": DELETE,
  "docker-clean": { verb: "Clean", doing: "Cleaning", done: "cleaned" },
  "volume-delete": DELETE,
  "volume-prune": { verb: "Purge", doing: "Purging", done: "purged" },
};

/**
 * What the action is on: "web of shop", "shop", "shop and its volumes", "the Claude session of shop",
 * "the Nursery", "Docker", "the volume shop_db", "the orphan volumes old_db, scratch".
 */
function subject({ action, proto, service, volumes = [] }: ActionTarget): string {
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

/** Once it succeeded: "web of shop restarted.", "The Nursery restarted.". */
export function actionDone(target: ActionTarget): string {
  const text = subject(target);
  return `${text.replace(/^the /, "The ")} ${VERBS[target.action].done}.`;
}
