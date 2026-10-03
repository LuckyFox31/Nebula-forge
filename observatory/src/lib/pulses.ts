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
