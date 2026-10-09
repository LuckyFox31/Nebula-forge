import { describe, expect, it } from "vitest";
import { createI18n } from "vue-i18n";
import { ACTIVITY_ORIGINS } from "../shared/activity.ts";
import { initialLocale, LOCALES, MESSAGES } from "../src/i18n/locales.ts";

// The four languages of the Observatory have exactly the same texts (ADR 0019): English is the source,
// and each parameter of an English text is in its translations.

type Tree = { [key: string]: string | Tree };

function leaves(tree: Tree, prefix = ""): Map<string, string> {
  const found = new Map<string, string>();
  for (const [key, value] of Object.entries(tree)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") found.set(path, value);
    else for (const [inner, text] of leaves(value, path)) found.set(inner, text);
  }
  return found;
}

const parameters = (text: string) => new Set([...text.matchAll(/\{(\w+)\}/g)].map((match) => match[1]));
const english = leaves(MESSAGES.en as Tree);

describe("locale files", () => {
  it.each(LOCALES.filter((locale) => locale !== "en"))("%s has exactly the keys of English", (locale) => {
    expect([...leaves(MESSAGES[locale] as Tree).keys()].sort()).toEqual([...english.keys()].sort());
  });

  it.each(LOCALES.filter((locale) => locale !== "en"))("%s keeps every parameter of the English texts", (locale) => {
    const translated = leaves(MESSAGES[locale] as Tree);
    for (const [key, text] of english) {
      expect(parameters(translated.get(key) ?? ""), `${locale}: ${key}`).toEqual(parameters(text));
    }
  });

  it.each(LOCALES)("%s has no empty text", (locale) => {
    for (const [key, text] of leaves(MESSAGES[locale] as Tree)) expect(text.trim(), `${locale}: ${key}`).not.toBe("");
  });

  it.each(LOCALES)("%s keeps the plural forms of English", (locale) => {
    const translated = leaves(MESSAGES[locale] as Tree);
    for (const [key, text] of english) {
      expect(translated.get(key)!.split(" | ").length, `${locale}: ${key}`).toBe(text.split(" | ").length);
    }
  });
});

describe("the origins of Activity", () => {
  // Activity shows activity.origins.<origin>, code-server included, whose key holds a dash.
  it.each(LOCALES)("%s names each of them", (locale) => {
    const i18n = createI18n({ legacy: false, locale, messages: MESSAGES, missingWarn: false, fallbackWarn: false });
    for (const origin of ACTIVITY_ORIGINS) {
      const key = `activity.origins.${origin}`;
      expect(i18n.global.t(key), key).toBe(leaves(MESSAGES[locale] as Tree).get(key));
    }
  });
});

describe("initial language", () => {
  it("is the one chosen on the Device, once chosen", () => {
    expect(initialLocale("de", ["fr-FR"])).toBe("de");
  });

  it("is the first language of the browser among the four, whatever its region", () => {
    expect(initialLocale(null, ["ja-JP", "es-MX", "fr"])).toBe("es");
    expect(initialLocale(null, ["fr-CA"])).toBe("fr");
  });

  it("is English otherwise, or when the choice kept is not a language of the Observatory", () => {
    expect(initialLocale(null, ["ja-JP", "pt-BR"])).toBe("en");
    expect(initialLocale("it", [])).toBe("en");
  });
});
