// The tone of a state, the same everywhere: green when it runs or succeeded, amber on the way or
// held back, red when it failed, grey otherwise. A state that runs is "live": its dot pulses.

export type Tone = "success" | "warning" | "danger" | "muted";

const TONES: Record<string, Tone> = {
  running: "success",
  active: "success",
  succeeded: "success",
  success: "success",
  healthy: "success",
  activating: "warning",
  deactivating: "warning",
  partial: "warning",
  restarting: "warning",
  created: "warning",
  paused: "warning",
  orphan: "warning",
  quota: "warning",
  starting: "warning",
  "pending-install": "warning",
  suspended: "warning",
  "needs-key": "danger",
  tracked: "success",
  done: "success",
  installable: "success",
  invalid: "danger",
  modified: "warning",
  missing: "danger",
  skipped: "muted",
  failed: "danger",
  failure: "danger",
  timeout: "danger",
  unhealthy: "danger",
  unreadable: "danger",
};

export function toneOf(state: string): Tone {
  return TONES[state] ?? "muted";
}

export function isLive(state: string): boolean {
  return state === "running" || state === "active";
}
