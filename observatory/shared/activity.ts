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

/** The actions on a single Pulsar of a Proto, besides its creation and its edit: each one has a route on it. */
export const PULSAR_ACTIONS = ["pause", "resume", "delete", "run"] as const;

/** The actions on the Pulsars, as Activity lists them: on one Pulsar, or on all of them (the global switch). */
export const PULSAR_ACTIVITY_ACTIONS = [
  "pulsar-create",
  "pulsar-edit",
  ...PULSAR_ACTIONS.map((action) => `pulsar-${action}` as const),
  "pulsars-pause-all",
  "pulsars-resume-all",
] as const;

/** Whether the action pauses or resumes all the Pulsars, on no Proto. */
export function isPulsarsSwitch(action: ActivityAction): boolean {
  return action === "pulsars-pause-all" || action === "pulsars-resume-all";
}

/** What the Observatory does, through the nebula CLI: the actions on the containers, the Previews and the Claude sessions, the birth and the end of a Proto, those on the disk of Docker and those on the Pulsars. */
export const ACTIVITY_ACTIONS = [
  ...PROTO_ACTIONS,
  ...PREVIEW_ACTIONS,
  ...SESSION_ACTIVITY_ACTIONS,
  ...LIFECYCLE_ACTIONS,
  ...DISK_ACTIONS,
  ...PULSAR_ACTIVITY_ACTIONS,
] as const;
export type ActivityAction = (typeof ACTIVITY_ACTIONS)[number];

/** An action, on a whole Proto, a single service or Pulsar of it, the disk of Docker, or all the Pulsars. */
export interface ActionTarget {
  action: ActivityAction;
  /** The Proto it acts on; NURSERY for the session of the Nursery; null for the disk of Docker and all the Pulsars. */
  proto: string | null;
  /** The single service it acts on; null for the whole Proto. */
  service: string | null;
  /** The volumes it deletes, for volume-delete and volume-prune; absent otherwise. */
  volumes?: string[];
  /** The Pulsar it acts on, for the actions on a single Pulsar; absent otherwise. */
  pulsar?: string;
}

/** The key of the actions on the disk of Docker: never the name of a Proto, which has no colon. */
export const DOCKER_DISK = ":docker";

/** The key of the global switch of the Pulsars, apart from the disk of Docker. */
export const ALL_PULSARS = ":pulsars";

/**
 * What an action runs on, one at a time: its Proto; a Pulsar, as <proto>.<pulsar> like the CLI names
 * it (a Proto has no dot), apart from the containers of its Proto; the disk of Docker; or all the Pulsars.
 */
export function actionKey(target: ActionTarget): string {
  if (target.pulsar !== undefined) return `${target.proto}.${target.pulsar}`;
  if (target.proto !== null) return target.proto;
  return isPulsarsSwitch(target.action) ? ALL_PULSARS : DOCKER_DISK;
}

export interface ActivityEntry extends ActionTarget {
  id: number;
  /** When the action was asked, in milliseconds since the epoch. */
  at: number;
  result: "succeeded" | "failed";
  /** The message of the CLI when it failed; null otherwise. */
  error: string | null;
}
