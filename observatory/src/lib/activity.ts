import type { ActionTarget, ActivityAction } from "../../shared/activity";

const VERBS: Record<ActivityAction, { verb: string; doing: string; done: string }> = {
  start: { verb: "Start", doing: "Starting", done: "started" },
  stop: { verb: "Stop", doing: "Stopping", done: "stopped" },
  restart: { verb: "Restart", doing: "Restarting", done: "restarted" },
  expose: { verb: "Expose", doing: "Exposing", done: "exposed" },
  unexpose: { verb: "Unexpose", doing: "Unexposing", done: "no longer exposed" },
};

function subject({ proto, service }: ActionTarget): string {
  return service ? `${service} of ${proto}` : proto;
}

/** The action, as Activity lists it: "Restart web of shop". */
export function actionLabel(target: ActionTarget): string {
  return `${VERBS[target.action].verb} ${subject(target)}`;
}

/** While it runs: "Restarting web of shop…". */
export function actionPending(target: ActionTarget): string {
  return `${VERBS[target.action].doing} ${subject(target)}…`;
}

/** Once it succeeded: "web of shop restarted.". */
export function actionDone(target: ActionTarget): string {
  return `${subject(target)} ${VERBS[target.action].done}.`;
}
