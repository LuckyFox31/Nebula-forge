import { type Planning, sortDays, WEEKDAYS } from "../../shared/planning.ts";
import { type Locale, MESSAGES } from "../i18n/locales.ts";

// The readable phrase of a Planning, in a language: "Every Monday and Thursday at 03:00". No Vue here,
// the tests read it as is: the texts come from the locale files, the names of the days from Intl.

const pad = (value: number) => String(value).padStart(2, "0");

function fill(template: string, values: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_, key: string) => values[key] ?? "");
}

/** The name of a day of the week in a language: 1 January 2024 was a Monday. */
function dayName(day: (typeof WEEKDAYS)[number], locale: Locale): string {
  const date = new Date(Date.UTC(2024, 0, 1 + WEEKDAYS.indexOf(day)));
  return new Intl.DateTimeFormat(locale, { weekday: "long", timeZone: "UTC" }).format(date);
}

export function describePlanning(planning: Planning, locale: Locale): string {
  const phrase = MESSAGES[locale].planning.phrase;
  const time = planning.mode === "hourly" ? "" : `${pad(planning.hour)}:${pad(planning.minute)}`;
  switch (planning.mode) {
    case "hourly":
      return fill(phrase.hourly, { minute: String(planning.minute) });
    case "daily":
      return fill(phrase.daily, { time });
    case "weekly": {
      const days = sortDays(planning.days);
      if (days.length === WEEKDAYS.length) return fill(phrase.everyDay, { time });
      const names = new Intl.ListFormat(locale, { type: "conjunction" }).format(days.map((day) => dayName(day, locale)));
      return fill(phrase.weekly, { days: names, time });
    }
    case "monthly":
      return fill(phrase.monthly, { day: String(planning.day), time });
  }
}
