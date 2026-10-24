// The sections of the Observatory, without Vue: the names of their routes, and the section a route
// belongs to, which the sidebar, the tab bar of the phone and the shared menu mark as the current page
// (aria-current). Kept apart from navigation.ts, which adds their icons, to be tested without Vue.

/**
 * The routes of the sections, in the order of the sidebar, the shared menu and the command palette. The
 * Inbox (#200) is added here, after the Overview, with its entry in SECTIONS (navigation.ts).
 */
export const SECTION_ROUTES = ["overview", "protos", "repositories", "guests", "configurations", "volumes", "clean", "activity"] as const;
export type SectionRoute = (typeof SECTION_ROUTES)[number];

/** A place of the navigation: a section, or the page Account, reached from the account block and the shared menu. */
export type NavRoute = SectionRoute | "account";

/** The routes of a Proto that are not named after it: they belong to the section Protos too. */
const PROTO_ROUTES = new Set(["proto", "logs", "pulsar", "code-server", "chart"]);

/**
 * The section a route belongs to: itself, or the section its name starts with (configurations-skills,
 * repositories-review), every page of a Proto belonging to Protos. null for a route out of the frame,
 * such as the login page.
 */
export function sectionOf(routeName: string | symbol | null | undefined): NavRoute | null {
  if (typeof routeName !== "string") return null;
  if (routeName === "account") return "account";
  if (PROTO_ROUTES.has(routeName) || routeName.startsWith("proto-")) return "protos";
  return SECTION_ROUTES.find((section) => routeName === section || routeName.startsWith(`${section}-`)) ?? null;
}
