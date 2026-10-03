import { useColorMode } from "@vueuse/core";

// The theme of the Observatory: light, dark or automatic (that of the Device), kept on the Device.
// public/theme.js applies it before the first paint, under the same key.

export const THEMES = ["light", "dark", "auto"] as const;
export type Theme = (typeof THEMES)[number];

export function useTheme() {
  return useColorMode({ storageKey: "nebula-theme", attribute: "class", modes: { light: "", dark: "dark" }, disableTransition: true });
}
