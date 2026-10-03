import { createI18n } from "vue-i18n";
import { initialLocale, type Locale, MESSAGES } from "./locales.ts";
import type { Messages } from "./en.ts";

// vue-i18n, in the Composition API mode: English is the source and the fallback. The language chosen
// in the Observatory is kept on the Device.

const STORAGE_KEY = "nebula-language";

function stored(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

export const i18n = createI18n<[Messages], Locale, false>({
  legacy: false,
  locale: initialLocale(stored(), navigator.languages ?? [navigator.language]),
  fallbackLocale: "en",
  messages: MESSAGES,
  missingWarn: false,
  fallbackWarn: false,
});

document.documentElement.lang = i18n.global.locale.value;

/** The language of the interface now: dates, numbers and sizes follow it. */
export function currentLocale(): Locale {
  return i18n.global.locale.value;
}

/** Changes the language, and keeps it on the Device. */
export function setLocale(locale: Locale) {
  i18n.global.locale.value = locale;
  document.documentElement.lang = locale;
  try {
    localStorage.setItem(STORAGE_KEY, locale);
  } catch {
    // A private window may refuse it: the choice lasts until the page closes.
  }
}

export { LOCALES, LOCALE_NAMES, type Locale } from "./locales.ts";
