import { fromOnCalendar, nextRuns } from "../shared/planning.ts";
import { DEMO_TIMEZONE } from "./state.ts";

// When the schedule of a Pulsar of the demo next comes. The simple modes of the Planning are computed
// as systemd would; an expression of the Advanced mode is only recognised, not computed: the demo
// gives it the next hour, as a plausible value.

const SHORTHANDS = ["minutely", "hourly", "daily", "weekly", "monthly", "yearly", "annually", "quarterly", "semiannually"];
const EXPRESSION = /^(?:[A-Z][a-z]{2}(?:(?:,|\.\.)[A-Z][a-z]{2})* )?(?:[\d*]{1,4}-[\d*/,.]+-[\d*/,.~]+ )?[\d*/,.]+:[\d*/,.]+(?::[\d*/,.]+)?(?: [A-Za-z_/+-]+)?$/;

/** The next time the schedule comes, in UTC as the CLI gives it; null when it is no calendar expression. */
export function nextPulse(schedule: string, now: number): string | null {
  const planning = fromOnCalendar(schedule);
  if (planning) return new Date(nextRuns(planning, now, DEMO_TIMEZONE, 1)[0]!).toISOString().replace(".000Z", "Z");
  if (!SHORTHANDS.includes(schedule) && !EXPRESSION.test(schedule)) return null;
  const hour = 60 * 60 * 1000;
  return new Date(Math.ceil((now + 1) / hour) * hour).toISOString().replace(".000Z", "Z");
}
