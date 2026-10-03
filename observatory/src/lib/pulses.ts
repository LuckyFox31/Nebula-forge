import type { PulseStatus } from "../../shared/pulsars";
import { i18n } from "@/i18n";

const STATUSES: readonly string[] = ["success", "failure", "timeout", "quota", "skipped"] satisfies PulseStatus[];

/** The status of a Pulse, as a badge says it; an unknown one from a newer CLI, as it comes. */
export function pulseStatusLabel(status: string): string {
  return STATUSES.includes(status) ? i18n.global.t(`pulsars.statuses.${status}`) : status;
}
