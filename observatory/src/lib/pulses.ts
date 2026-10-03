import type { PulseStatus } from "../../shared/pulsars";

const STATUS_LABELS: Record<PulseStatus, string> = {
  success: "Succeeded",
  failure: "Failed",
  timeout: "Timed out",
  quota: "Usage limit",
  skipped: "Skipped",
};

/** The status of a Pulse, as a badge says it; an unknown one from a newer CLI, as it comes. */
export function pulseStatusLabel(status: string): string {
  return STATUS_LABELS[status as PulseStatus] ?? status;
}

/** A moment of the CLI, ISO 8601, in the time of the Device: "3 Oct 2026, 03:00". */
export function formatMoment(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** A duration in seconds: "42 s", "3 min 12 s". */
export function formatDuration(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const rest = Math.floor(seconds % 60);
  return minutes ? `${minutes} min ${rest} s` : `${rest} s`;
}
