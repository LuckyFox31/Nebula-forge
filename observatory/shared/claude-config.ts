// Shared by the server and the interface: the configuration of Claude of a level (ADR 0021), its
// CLAUDE.md and its settings.json, as nebula config show gives it (nebula config --help).

import type { ConfigAction } from "./activity.ts";

/** A file of the configuration, as read by the CLI. */
export interface ConfigFile {
  path: string;
  /** The SHA-256 of the file, which a write expects; "none" without a file. */
  sha256: string;
  /** Its text; "" without a file. */
  text: string;
  /**
   * Of a Proto: whether it is committed as it is on disk, which its Pulsars need, once pushed (ADR
   * 0018). null for a global one.
   */
  committed: boolean | null;
}

export interface SettingsFile extends ConfigFile {
  /** Why its text is no JSON object; null otherwise. */
  error: string | null;
}

/** What nebula config show prints of a level. */
export interface ClaudeConfig {
  level: "global" | "proto";
  /** The Proto of the level; null when global. */
  proto: string | null;
  claude_md: ConfigFile;
  settings: SettingsFile;
  /** The settings Ansible enforces for every session, by their path (permissions.defaultMode): never changed by the CLI, nor set by a Proto. */
  managed: Record<string, unknown>;
}

/** The files the Observatory writes, each with its route (and its name for nebula config write) and its action in Activity. */
export const CONFIG_FILES = ["settings", "claude-md"] as const;
export type ConfigFileName = (typeof CONFIG_FILES)[number];

const ACTIONS: Record<ConfigFileName, ConfigAction> = { settings: "config-settings", "claude-md": "config-claude-md" };

/** The action in Activity of a write of a file. */
export function configAction(file: ConfigFileName): ConfigAction {
  return ACTIONS[file];
}

/** The file an action writes. */
export function configFile(action: ConfigAction): ConfigFileName {
  return action === "config-settings" ? "settings" : "claude-md";
}

/** The route of the configuration of a level in the API: global with no Proto. */
export function configPath(proto: string | null): string {
  return proto === null ? "/configurations/global/claude" : `/configurations/protos/${encodeURIComponent(proto)}/claude`;
}

/**
 * The exit status of a write of the CLI over a file it was given the SHA-256 of (--expect), when the file changed since
 * it was read, by the session of the Proto maybe: nebula config write, nebula proto env, nebula proto blueprint.
 */
export const FILE_CHANGED_STATUS = 3;

/** A SHA-256 as the CLI prints it: --expect of a file that must be there (a Chart replaced, renamed, removed). */
export const SHA256_DIGEST = /^[0-9a-f]{64}$/;

/** What --expect of nebula config write takes: a SHA-256, or none when there was no file. */
export const EXPECTED_DIGEST = new RegExp(`^(?:${SHA256_DIGEST.source.slice(1, -1)}|none)$`);

/** The models the form offers, as aliases of Claude Code; another value of the file is kept as is. */
export const MODELS = ["opus", "sonnet", "haiku"] as const;

/** The effort levels Claude Code takes in effortLevel. */
export const EFFORTS = ["low", "medium", "high", "xhigh"] as const;

export type Settings = Record<string, unknown>;

/** The settings of a text, when it holds a JSON object; null otherwise. "" is no settings yet: {}. */
export function parseSettings(text: string): Settings | null {
  if (text.trim() === "") return {};
  try {
    const value: unknown = JSON.parse(text);
    return typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Settings) : null;
  } catch {
    return null;
  }
}

/** A step of a path that holds no object: the value at the path cannot be read, and no value equals it. */
const BLOCKED = Symbol("blocked");

/** The value at a dotted path of the settings (permissions.defaultMode); undefined without one, BLOCKED when a step holds no object. */
function settingAt(settings: Settings, path: string): unknown {
  let value: unknown = settings;
  for (const key of path.split(".")) {
    if (value === undefined) return undefined;
    if (typeof value !== "object" || value === null || Array.isArray(value)) return BLOCKED;
    value = (value as Settings)[key];
  }
  return value;
}

/** The settings with what Ansible enforces merged in, as the claude role merges it: by dotted path. */
export function withManaged(settings: Settings, managed: Record<string, unknown>): Settings {
  const result = structuredClone(settings);
  for (const [path, value] of Object.entries(managed)) {
    const keys = path.split(".");
    let parent = result;
    for (const key of keys.slice(0, -1)) {
      const next = parent[key];
      parent = parent[key] = typeof next === "object" && next !== null && !Array.isArray(next) ? (next as Settings) : {};
    }
    parent[keys[keys.length - 1]!] = value;
  }
  return result;
}

/** A string setting of the form: its value, "" when absent; another type is kept out of the form. */
export function stringSetting(settings: Settings, key: string): string {
  const value = settings[key];
  return typeof value === "string" ? value : "";
}

/** The settings with the choices of the form: "" removes the key, leaving Claude Code its default. */
export function withChoices(settings: Settings, choices: Record<string, string>): Settings {
  const result = { ...settings };
  for (const [key, value] of Object.entries(choices)) {
    if (value === "") delete result[key];
    else result[key] = value;
  }
  return result;
}

/** The text of settings as written: indented, ending with a new line. */
export function settingsText(settings: Settings): string {
  return `${JSON.stringify(settings, null, 2)}\n`;
}

/**
 * The managed settings a text changes, checked before it is saved, as the CLI checks it: globally,
 * each has its value or none; on a Proto, none or the one its file already has.
 */
export function changedManaged(settings: Settings, current: Settings, config: Pick<ClaudeConfig, "level" | "managed">): string[] {
  return Object.entries(config.managed)
    .filter(([path, value]) => {
      const given = settingAt(settings, path);
      if (given === undefined) return false;
      if (given === BLOCKED) return true;
      const allowed = config.level === "global" ? value : settingAt(current, path);
      return JSON.stringify(given) !== JSON.stringify(allowed);
    })
    .map(([path]) => path);
}
