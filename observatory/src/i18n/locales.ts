import de from "./de.ts";
import en from "./en.ts";
import es from "./es.ts";
import fr from "./fr.ts";

// The languages of the Observatory (ADR 0019), with no Vue here: the tests read it as is.

export const LOCALES = ["en", "fr", "es", "de"] as const;
export type Locale = (typeof LOCALES)[number];

export const MESSAGES = { en, fr, es, de } as const;

/** Each language in its own words, for the picker. */
export const LOCALE_NAMES: Record<Locale, string> = { en: "English", fr: "Français", es: "Español", de: "Deutsch" };

export function isLocale(value: string | null | undefined): value is Locale {
  return (LOCALES as readonly (string | null | undefined)[]).includes(value);
}

/**
 * The language the Observatory opens in: the one chosen on the Device if any, else the first language
 * of the browser among the four, whatever its region, else English.
 */
export function initialLocale(stored: string | null, languages: readonly string[]): Locale {
  if (isLocale(stored)) return stored;
  for (const language of languages) {
    const base = language.toLowerCase().split("-")[0]!;
    if (isLocale(base)) return base;
  }
  return "en";
}
