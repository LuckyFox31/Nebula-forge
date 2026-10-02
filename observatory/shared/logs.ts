// Shared by the server and the interface: the live logs of a service of a Proto.

/** How many of the last lines of a service a page receives before the new ones. */
export const LOG_LINES = 500;

/** The events of the stream of the logs: lines as they come, then end or failure, which close it. */
export type LogMessage =
  | { event: "lines"; data: { lines: string[] } }
  | { event: "end"; data: Record<string, never> }
  | { event: "failure"; data: { error: string } };
