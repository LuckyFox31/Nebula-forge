import type { Component } from "vue";
import { ICONS } from "@/lib/icons";
import type { SectionRoute } from "@/lib/sections";

export { type NavRoute, sectionOf, type SectionRoute } from "@/lib/sections";

// The sections of the Observatory, in the order of the sidebar, the shared menu of the phone and the
// command palette, each with its label and its icon.
export interface Section {
  route: SectionRoute;
  label: string;
  icon: Component;
}

export const SECTIONS: Section[] = [
  { route: "overview", label: "nav.overview", icon: ICONS.overview },
  { route: "inbox", label: "nav.inbox", icon: ICONS.inbox },
  { route: "protos", label: "nav.protos", icon: ICONS.proto },
  { route: "repositories", label: "nav.repositories", icon: ICONS.repository },
  { route: "guests", label: "nav.guests", icon: ICONS.guest },
  { route: "configurations", label: "nav.configurations", icon: ICONS.configurations },
  { route: "volumes", label: "nav.volumes", icon: ICONS.volume },
  { route: "clean", label: "nav.clean", icon: ICONS.clean },
  { route: "activity", label: "nav.activity", icon: ICONS.activity },
];

/**
 * The tabs of the bar at the bottom of the phone, before More, which opens the shared menu with every
 * section. The count of the Inbox shows as a badge on its tab.
 */
export const PHONE_TABS: SectionRoute[] = ["overview", "protos", "inbox"];
