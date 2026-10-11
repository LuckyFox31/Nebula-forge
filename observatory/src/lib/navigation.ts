import type { Component } from "vue";
import { ICONS } from "@/lib/icons";

// The sections of the Observatory, in the order of the sidebar and the command palette.
export interface Section {
  route: "overview" | "protos" | "repositories" | "guests" | "configurations" | "volumes" | "clean" | "activity";
  label: string;
  icon: Component;
}

export const SECTIONS: Section[] = [
  { route: "overview", label: "nav.overview", icon: ICONS.overview },
  { route: "protos", label: "nav.protos", icon: ICONS.proto },
  { route: "repositories", label: "nav.repositories", icon: ICONS.repository },
  { route: "guests", label: "nav.guests", icon: ICONS.guest },
  { route: "configurations", label: "nav.configurations", icon: ICONS.configurations },
  { route: "volumes", label: "nav.volumes", icon: ICONS.volume },
  { route: "clean", label: "nav.clean", icon: ICONS.clean },
  { route: "activity", label: "nav.activity", icon: ICONS.activity },
];
