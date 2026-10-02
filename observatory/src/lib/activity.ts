import type { ActivityAction } from "../../shared/activity";

/** What an action does, on a whole Proto or a single service of it. */
export interface ActionTarget {
  action: ActivityAction;
  proto: string | null;
  service: string | null;
}

const VERBS: Record<ActivityAction, { verb: string; doing: string; done: string }> = {
  start: { verb: "Start", doing: "Starting", done: "started" },
  stop: { verb: "Stop", doing: "Stopping", done: "stopped" },
  restart: { verb: "Restart", doing: "Restarting", done: "restarted" },
};

function subject({ proto, service }: ActionTarget): string {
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

/** Once it succeeded: "web of shop restarted.". */
export function actionDone(target: ActionTarget): string {
  return `${subject(target)} ${VERBS[target.action].done}.`;
}
