import { fromOnCalendar } from "../../shared/planning";
import { currentLocale } from "@/i18n";
import { describePlanning } from "@/lib/planning-phrase";

/** The Planning of a schedule in words, in the language of the interface; null for the Advanced mode. */
export function scheduleInWords(schedule: string): string | null {
  const planning = fromOnCalendar(schedule);
  return planning ? describePlanning(planning, currentLocale()) : null;
}
