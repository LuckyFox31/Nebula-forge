// Shared by the server and the interface: the journal of the actions of the Observatory, Activity.

/** What the Observatory does, through the nebula CLI: each one has a route on a whole Proto. */
export const ACTIVITY_ACTIONS = ["start", "stop", "restart"] as const;
export type ActivityAction = (typeof ACTIVITY_ACTIONS)[number];

/** An action, on a whole Proto or a single service of it. */
export interface ActionTarget {
  action: ActivityAction;
  /** The Proto it acts on. */
  proto: string;
  /** The single service it acts on; null for the whole Proto. */
  service: string | null;
}

export interface ActivityEntry extends ActionTarget {
  id: number;
  /** When the action was asked, in milliseconds since the epoch. */
  at: number;
  result: "succeeded" | "failed";
  /** The message of the CLI when it failed; null otherwise. */
  error: string | null;
}
