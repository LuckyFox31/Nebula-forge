// Shared by the server and the interface: the journal of the actions of the Observatory, Activity.

/** The actions on the containers of a Proto: each one has a route on a whole Proto. */
export const PROTO_ACTIONS = ["start", "stop", "restart"] as const;
export type ProtoAction = (typeof PROTO_ACTIONS)[number];

/** The actions on the Previews: each one has a route on a single service. */
export const PREVIEW_ACTIONS = ["expose", "unexpose"] as const;

/** The actions on a Claude session: each one has a route on the name of a Proto, or NURSERY. */
export const SESSION_ACTIONS = ["start", "stop", "restart"] as const;
export type SessionAction = (typeof SESSION_ACTIONS)[number];

/** The actions on a Claude session, as Activity lists them: apart from those on the containers. */
export const SESSION_ACTIVITY_ACTIONS = ["session-start", "session-stop", "session-restart"] as const satisfies readonly `session-${SessionAction}`[];

/** The name of the Nursery for the actions on its session, as for the CLI: never that of a Proto. */
export const NURSERY = "nursery";

/** Whether the action is on a Claude session, and with which verb of SESSION_ACTIONS; null otherwise. */
export function sessionAction(action: ActivityAction): SessionAction | null {
  return action.startsWith("session-") ? (action.slice("session-".length) as SessionAction) : null;
}

/** The birth and the end of a Proto: delete-with-volumes erases its volumes too, delete keeps them. */
export const LIFECYCLE_ACTIONS = ["create", "delete", "delete-with-volumes"] as const;

/** Whether the action deletes a Proto, its volumes kept or not. */
export function isDeletion(action: ActivityAction): boolean {
  return action === "delete" || action === "delete-with-volumes";
}

/** The actions on the disk of Docker, on no Proto: a clean, the deletion of a volume, the purge of the orphan ones. */
export const DISK_ACTIONS = ["docker-clean", "volume-delete", "volume-prune"] as const;

/** What the Observatory does, through the nebula CLI: the actions on the containers, the Previews and the Claude sessions, the birth and the end of a Proto, and those on the disk of Docker. */
export const ACTIVITY_ACTIONS = [
  ...PROTO_ACTIONS,
  ...PREVIEW_ACTIONS,
  ...SESSION_ACTIVITY_ACTIONS,
  ...LIFECYCLE_ACTIONS,
  ...DISK_ACTIONS,
] as const;
export type ActivityAction = (typeof ACTIVITY_ACTIONS)[number];

/** An action, on a whole Proto or a single service of it, or on the disk of Docker. */
export interface ActionTarget {
  action: ActivityAction;
  /** The Proto it acts on; NURSERY for the session of the Nursery; null for the disk of Docker. */
  proto: string | null;
  /** The single service it acts on; null for the whole Proto. */
  service: string | null;
  /** The volumes it deletes, for volume-delete and volume-prune; absent otherwise. */
  volumes?: string[];
}

/** The key of the actions on the disk of Docker: never the name of a Proto, which has no colon. */
export const DOCKER_DISK = ":docker";

/** What an action runs on, one at a time: its Proto, or the disk of Docker. */
export function actionKey(target: ActionTarget): string {
  return target.proto ?? DOCKER_DISK;
}

export interface ActivityEntry extends ActionTarget {
  id: number;
  /** When the action was asked, in milliseconds since the epoch. */
  at: number;
  result: "succeeded" | "failed";
  /** The message of the CLI when it failed; null otherwise. */
  error: string | null;
}
