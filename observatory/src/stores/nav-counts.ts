import { defineStore } from "pinia";
import { computed, shallowReactive } from "vue";
import type { NavRoute } from "../lib/sections.ts";

// The counts next to the sections, in the sidebar and the shared menu of the phone, and the badges of
// the tab bar: each one comes from a source, a function that reads a store, provided by whoever knows
// the count (the shell provides those of the Protos and the Guests, the Inbox provides its own). The
// store holds no number itself: a count is always that of its source, live.

/**
 * How a count looks: neutral, a faint figure (6 Protos); warn or bad, a filled chip, and a badge on the
 * tab of the phone, for what waits on the owner (the Inbox).
 */
export type NavCountTone = "neutral" | "warn" | "bad";

export interface NavCount {
  value: number;
  /** neutral by default. */
  tone?: NavCountTone;
  /** What a screen reader says instead of the bare figure, translated: "4 things need you". */
  label?: string;
}

/** Gives the count of a section, or null while it is unknown: nothing shows then, nor for 0. */
export type NavCountSource = () => NavCount | null;

export const useNavCountsStore = defineStore("nav-counts", () => {
  const sources = shallowReactive(new Map<NavRoute, NavCountSource>());

  /**
   * Gives the count of a section from now on, in place of any other source of it. Returns the function
   * that removes it, for a component that provides a count while it is mounted.
   */
  function provide(route: NavRoute, source: NavCountSource): () => void {
    sources.set(route, source);
    return () => {
      if (sources.get(route) === source) sources.delete(route);
    };
  }

  /** The counts to show, by section: those known and above 0. */
  const counts = computed(() => {
    const shown: Partial<Record<NavRoute, NavCount>> = {};
    for (const [route, source] of sources) {
      const count = source();
      if (count && count.value > 0) shown[route] = { tone: "neutral", ...count };
    }
    return shown;
  });

  /** Whether a count is an alert: a badge on the tab of the phone, a chip in the sidebar. */
  function alerts(count: NavCount | undefined): boolean {
    return count !== undefined && count.tone !== undefined && count.tone !== "neutral";
  }

  return { provide, counts, alerts };
});
