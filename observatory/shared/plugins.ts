// Shared by the server and the interface: the marketplaces and plugins of Claude of a level (ADR 0021), as
// nebula config plugin show gives them (nebula config plugin --help). The CLI changes them through claude
// plugin itself: at the scope user globally, project on a Proto.

/** A marketplace a level declares: a repository of GitHub, maybe pinned on a branch or tag. */
export interface Marketplace {
  name: string;
  /** As declared in the settings.json of the level. */
  source: Record<string, unknown>;
  /** Its repository of GitHub, or the URL of its git; null otherwise. */
  repository: string | null;
  /** The ref it is pinned on; null for its default branch. */
  ref: string | null;
}

/** A plugin installed at a level. */
export interface InstalledPlugin {
  /** plugin@marketplace. */
  id: string;
  name: string;
  marketplace: string;
  version: string | null;
  /**
   * The version its marketplace offers, as last cloned on the server (its marketplace.json, else the plugin.json
   * of the plugin); null when unknown. Newer when it differs from version: an update installs it.
   */
  available_version: string | null;
  enabled: boolean;
  /** The names of its Skills, sorted. */
  skills: string[];
  /** Those also copied as Skills the sessions of the level see: Claude would show them twice. */
  duplicates: string[];
}

/** A plugin of a known marketplace, not installed at the level. */
export interface AvailablePlugin {
  id: string;
  name: string;
  marketplace: string;
  description: string;
  /** As its marketplace offers it; null when unknown. */
  version: string | null;
  skills: string[];
  duplicates: string[];
}

/** What nebula config plugin show prints of a level. */
export interface PluginConfig {
  level: "global" | "proto";
  proto: string | null;
  /** The settings.json where its marketplaces are declared and its plugins enabled. */
  settings: string;
  /** Of a Proto: whether that file is committed as it is on disk; null for the global level. */
  committed: boolean | null;
  /** Why claude could not list the plugins; null otherwise. */
  error: string | null;
  marketplaces: Marketplace[];
  plugins: InstalledPlugin[];
  available: AvailablePlugin[];
}

/** What can be done to a plugin, each a route on it and a verb of claude plugin. */
export const PLUGIN_VERBS = ["install", "enable", "disable", "update", "uninstall"] as const;
export type PluginVerb = (typeof PLUGIN_VERBS)[number];

/** The route of the plugins of a level in the API: global with no Proto. */
export function pluginsPath(proto: string | null): string {
  return proto === null ? "/configurations/global/plugins" : `/configurations/protos/${encodeURIComponent(proto)}/plugins`;
}

/** What Activity notes of a marketplace that is added: its address, and the ref it is pinned on. */
export function marketplaceLabel(address: string, ref: string | null): string {
  return ref ? `${address}#${ref}` : address;
}

/**
 * The version an update would install, when its marketplace offers another one than the plugin has; null
 * otherwise. Claude Code installs what the marketplace gives, so "another" is enough: no order of versions.
 */
export function newerVersion(plugin: Pick<InstalledPlugin, "version" | "available_version">): string | null {
  const offered = plugin.available_version;
  return offered !== null && offered !== plugin.version ? offered : null;
}
