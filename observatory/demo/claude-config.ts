import { createHash } from "node:crypto";
import { type ClaudeConfig, type ConfigFileName, changedManaged, parseSettings, settingsText, withManaged } from "../shared/claude-config.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The configuration of Claude of the demo, as nebula config shows and writes it (ADR 0021): its
// CLAUDE.md and its settings.json, global or of a Proto, with the same checks and refusals.

/** What the claude role enforces in ~/.claude/settings.json. */
const MANAGED = { "permissions.defaultMode": "auto" };

/** The files of a level of the demo: null for a file that does not exist. */
export interface DemoConfigFiles {
  claude_md: string | null;
  settings: string | null;
}

/** The files of each level: "" for the global one, else the name of the Proto. */
export type DemoConfigs = Record<string, DemoConfigFiles>;

/** The configuration the demo starts with: a global one, and a CLAUDE.md on shop. */
export function seedConfigs(): DemoConfigs {
  return {
    "": {
      claude_md: "# Rules for every session\n\n- Answer in English, briefly.\n- Run the tests before saying a change works.\n",
      settings: settingsText({ permissions: { defaultMode: "auto" }, model: "sonnet" }),
    },
    shop: {
      claude_md: "# Shop\n\nA Vite storefront with a Postgres database. Run `npm test` in the web container.\n",
      settings: null,
    },
  };
}

/** The configuration of a level, as nebula config show prints it. */
export function showConfig(state: DemoState, proto: string | null): ClaudeConfig {
  const files = levelFiles(state, proto);
  const home = proto === null ? "/home/dev/.claude" : `/home/dev/protos/${proto}`;
  const committed = proto === null ? null : false;
  const settings = files.settings ?? "";
  return {
    level: proto === null ? "global" : "proto",
    proto,
    claude_md: { path: `${home}/CLAUDE.md`, sha256: digest(files.claude_md), text: files.claude_md ?? "", committed },
    settings: {
      path: proto === null ? `${home}/settings.json` : `${home}/.claude/settings.json`,
      sha256: digest(files.settings),
      text: settings,
      error: files.settings !== null && parseSettings(settings) === null ? "settings.json is no JSON object" : null,
      committed,
    },
    managed: MANAGED,
  };
}

/** Writes a file of a level as nebula config write does: status 3 when it changed since read. */
export function writeConfig(state: DemoState, file: ConfigFileName, proto: string | null, expected: string, text: string): string {
  const files = levelFiles(state, proto);
  const key = file === "settings" ? "settings" : "claude_md";
  const path = showConfig(state, proto)[key].path;
  if (digest(files[key]) !== expected) throw new DemoError(`${path} changed since it was read: read it again`, 3);
  if (file === "settings") {
    const settings = parseSettings(text);
    if (settings === null || text.trim() === "") throw new DemoError("the settings given is no JSON object");
    const current = parseSettings(files.settings ?? "") ?? {};
    const level = proto === null ? "global" : "proto";
    const [changed] = changedManaged(settings, current, { level, managed: MANAGED });
    if (changed !== undefined) {
      const value = JSON.stringify(MANAGED[changed as keyof typeof MANAGED]);
      throw new DemoError(
        proto === null
          ? `${changed} is managed by Ansible (${value}): nebula never changes it`
          : `${changed} is managed by Ansible (${value}) for every session: a Proto never sets it, since it would win over the global one`,
      );
    }
    files.settings = settingsText(proto === null ? withManaged(settings, MANAGED) : settings);
  } else {
    files.claude_md = text;
  }
  state.configs[proto ?? ""] = files;
  return proto === null
    ? `Wrote ${path}: every Claude session reads it once restarted, the Nursery and the Pulsars included\n`
    : `Wrote ${path}, not committed: the session of ${proto} reads it once restarted, its Pulsars once committed and pushed\n`;
}

function levelFiles(state: DemoState, proto: string | null): DemoConfigFiles {
  if (proto !== null && !state.protos.some((candidate) => candidate.name === proto)) {
    throw new DemoError(`no Proto named '${proto}' in /home/dev/protos: see nebula proto list`);
  }
  return { ...(state.configs[proto ?? ""] ?? { claude_md: null, settings: null }) };
}

function digest(text: string | null): string {
  return text === null ? "none" : createHash("sha256").update(text).digest("hex");
}
