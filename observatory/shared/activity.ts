// Shared by the server and the interface: the journal of the actions of the Observatory, Activity.

/** What the Observatory did, through the nebula CLI. */
export type ActivityAction = "start" | "stop" | "restart";

export interface ActivityEntry {
  id: number;
  /** When the action was asked, in milliseconds since the epoch. */
  at: number;
  action: ActivityAction;
  /** The Proto it acted on. */
  proto: string | null;
  /** The single service it acted on; null for the whole Proto. */
  service: string | null;
  result: "succeeded" | "failed";
  /** The message of the CLI when it failed; null otherwise. */
  error: string | null;
}
