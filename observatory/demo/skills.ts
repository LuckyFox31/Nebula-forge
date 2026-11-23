import type { InstalledSkill, SkillSource, SourceSkill } from "../shared/skills.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The Skills of the demo mode: the sources the demo CLI pretends to clone, without the network, and
// what nebula skill does with them, with the same JSON and refusals as the real CLI.

/** A repository of GitHub of the demo: its commit, and its Skills. */
interface DemoSource {
  commit: string;
  skills: SourceSkill[];
}

/** The commit the Skills of mattpocock/skills of the demo were installed at: their source has a newer one since. */
const OLDER_COMMIT = "5d02c7a9e1f3b4c6d8e0a2b4c6d8e0f1a3b5c7d9";

function skill(path: string, description: string, error: string | null = null): SourceSkill {
  return { name: path.split("/").pop()!, description, path, error };
}

/** The sources the demo knows, by owner/repository: any other is not found, as on GitHub. */
export const DEMO_SOURCES: Record<string, DemoSource> = {
  "mattpocock/skills": {
    commit: "8c41f0e2b7d9a3c5e6f1029384756abcdef01234",
    skills: [
      skill("skills/codebase-design", "Shared vocabulary for designing deep modules."),
      skill("skills/diagnosing-bugs", "Diagnosis loop for hard bugs and performance regressions."),
      skill("skills/grilling", "Grill the user relentlessly about a plan, decision, or idea."),
      skill("skills/prototype", "Build a throwaway prototype to answer a design question."),
      skill("skills/tdd", "Test-driven development: red, green, refactor."),
      skill("skills/writing-for-agents", "Writing documents for agents: skills, AGENTS.md, CLAUDE.md."),
    ],
  },
  "nebula-protos/house-skills": {
    commit: "1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e",
    skills: [
      skill("deploy-stellar", "Deploy a Proto as a Stellar, the way we do it."),
      skill("review-checklist", "Review a pull request against our checklist."),
      { name: "Release_Notes", description: "Write the release notes.", path: "release-notes", error: "invalid name 'Release_Notes': a Skill is named with 1 to 64 lowercase letters, digits and dashes, as Claude Code requires" },
    ],
  },
};

const ADDRESS =
  /^(?:(?:https:\/\/)?(?:www\.)?github\.com\/)?([A-Za-z0-9][A-Za-z0-9-]{0,38})\/([A-Za-z0-9._-]+?)(?:\.git)?(?:\/tree\/([^/\s]+)(?:\/(\S*?))?)?\/?$/;
const ADDRESS_HELP =
  "owner/repository, https://github.com/owner/repository, or the address of a folder of it, https://github.com/owner/repository/tree/<branch>/<folder>";

/**
 * The installed Skills of the demo: global ones, a tracked, a modified in place and an unmanaged one
 * among them, those of mattpocock/skills at an older commit than their source's; and two on shop, one
 * committed and one not.
 */
export function seedSkills(now: number): InstalledSkill[] {
  const installed = new Date(now - 3 * 24 * 60 * 60 * 1000).toISOString().replace(/\.\d+Z$/, "Z");
  const tracked = (repository: string, path: string, status: InstalledSkill["status"], proto: string | null = null, committed = false): InstalledSkill => {
    const source = DEMO_SOURCES[repository]!;
    const found = source.skills.find((candidate) => candidate.path === path)!;
    return {
      level: proto === null ? "global" : "proto", proto, name: found.name, description: found.description, status,
      source: repository, ref: null, path, commit: repository === "mattpocock/skills" ? OLDER_COMMIT : source.commit, installed,
      committed: proto === null ? null : committed, latest: null, latest_error: null,
    };
  };
  return [
    tracked("mattpocock/skills", "skills/grilling", "tracked"),
    tracked("mattpocock/skills", "skills/tdd", "modified"),
    { level: "global", proto: null, name: "nebula-notes", description: "Notes Claude wrote on how this Nebula is set up.", status: "unmanaged", source: null, ref: null, path: null, commit: null, installed: null, committed: null, latest: null, latest_error: null },
    tracked("nebula-protos/house-skills", "deploy-stellar", "tracked", "shop", false),
    tracked("nebula-protos/house-skills", "review-checklist", "tracked", "shop", true),
  ];
}

/** "a", "a and b", "a, b and c": names as the real CLI joins them, sorted by the caller. */
function joinedNames(names: string[]): string {
  return names.length === 1 ? names[0]! : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** Whether the Skill is of the level: global with no Proto, else of that Proto. */
function atLevel(skill: InstalledSkill, proto: string | null): boolean {
  return skill.proto === proto;
}

/** nebula skill list --global, or --proto: the Skills of a level; with --check, the current commit of their sources. */
export function listSkills(state: DemoState, proto: string | null, check = false): InstalledSkill[] {
  return state.skills
    .filter((skill) => atLevel(skill, proto))
    .map((skill) => ({ ...skill, latest: check && skill.source && skill.status !== "missing" ? DEMO_SOURCES[skill.source]!.commit : null }));
}

/** Why a name cannot be installed at the level, as the real CLI words it; null when it can. */
function refusal(state: DemoState, name: string, proto: string | null): string | null {
  const present = state.skills.filter((skill) => skill.name === name && skill.status !== "missing");
  if (present.some((skill) => atLevel(skill, proto))) {
    return proto === null
      ? `a global Skill named ${name} is already installed: remove it first (nebula skill remove --global ${name})`
      : `${proto} already has a Skill named ${name}: remove it first (nebula skill remove --proto ${proto} ${name})`;
  }
  if (proto !== null) {
    return present.some((skill) => skill.proto === null)
      ? `a global Skill named ${name} is installed: Claude Code would prefer it, and the one of ${proto} would never be used. Use the global one, or remove it first (nebula skill remove --global ${name})`
      : null;
  }
  const protos = [...new Set(present.map((skill) => skill.proto!))].sort();
  if (protos.length === 0) return null;
  const names = joinedNames(protos);
  return `${names} ${protos.length === 1 ? "has" : "have"} a Skill named ${name}: Claude Code would prefer the global one, and ${protos.length === 1 ? `the one of ${names}` : "theirs"} would never be used. Remove it from ${names} first, or keep it there`;
}

/** nebula skill inspect --json: the Skills of a source of the demo, or of a folder of it. */
export function inspectSkills(address: string): SkillSource {
  const match = ADDRESS.exec(address.trim());
  const path = (match?.[4] ?? "").replace(/^\/+|\/+$/g, "");
  if (!match || match[2] === "." || match[2] === ".." || (path && path.split("/").some((part) => ["", ".", ".."].includes(part)))) {
    throw new DemoError(`'${address}' is not an address of GitHub: give ${ADDRESS_HELP}`);
  }
  const repository = `${match[1]}/${match[2]}`;
  const ref = match[3] ?? null;
  const where = repository + (ref ? ` at ${ref}` : "");
  const source = DEMO_SOURCES[repository];
  // Its default branch, or its commit, as the Skills page links it.
  if (!source || (ref !== null && ref !== "main" && !(ref.length >= 7 && source.commit.startsWith(ref)))) {
    throw new DemoError(
      `cannot read ${where}: GraphQL: Could not resolve to a Repository with the name '${repository}'. (repository)\nIt does not exist, or the server cannot read it: nebula reads the public repositories of GitHub, those of nebula-protos and those granted by a connected account only: ${match[1]} is no account connected to Nebula: of it, nebula reads the public repositories only`,
    );
  }
  const skills = source.skills.filter((candidate) => !path || candidate.path === path || candidate.path.startsWith(`${path}/`));
  if (path && !source.skills.some((candidate) => candidate.path === path || candidate.path.startsWith(`${path}/`))) {
    throw new DemoError(`no folder ${path} in ${where}`);
  }
  return { source: repository, ref, path: path || null, commit: source.commit, skills };
}

/** nebula skill add --global, or --proto: copies the chosen Skills of a source, each refused as the real CLI does. */
export function addSkills(state: DemoState, address: string, names: string[], proto: string | null, now: number): string {
  const found = inspectSkills(address);
  const chosen = [...new Set(names)].map((name) => {
    const candidate = found.skills.find((skill) => skill.name === name);
    if (!candidate) throw new DemoError(`no Skill named ${name} in ${found.source}: see nebula skill inspect ${address}`);
    if (candidate.error) throw new DemoError(`cannot install ${candidate.path} of ${found.source}: ${candidate.error}`);
    const refused = refusal(state, name, proto);
    if (refused) throw new DemoError(refused);
    return candidate;
  });
  const installed = new Date(now).toISOString().replace(/\.\d+Z$/, "Z");
  for (const candidate of chosen) {
    // Never committed: Nebula leaves that to the owner of the Proto.
    state.skills.push({
      level: proto === null ? "global" : "proto", proto, name: candidate.name, description: candidate.description, status: "tracked",
      source: found.source, ref: found.ref, path: candidate.path, commit: found.commit, installed, committed: proto === null ? null : false,
      latest: null, latest_error: null,
    });
  }
  state.skills.sort((a, b) => a.name.localeCompare(b.name));
  const where = proto === null ? "for every session" : `on ${proto}`;
  return (
    chosen.map((candidate) => `Installed the Skill ${candidate.name} ${where}, from ${found.source} (${found.commit.slice(0, 12)})\n`).join("") +
    (proto === null ? "" : `They are not committed: the Pulsars of ${proto} see them once committed and pushed, which nebula never does\n`)
  );
}

/**
 * nebula skill update --global, or --proto: a Skill (name), or every Skill of the level from a source,
 * at the current commit of its source; refused, all of them, when one was modified in place, unless
 * force overwrites it.
 */
export function updateSkills(state: DemoState, proto: string | null, what: { name: string } | { address: string }, force: boolean, now: number): string {
  const level = proto === null ? "--global" : `--proto ${proto}`;
  const ofLevel = state.skills.filter((skill) => atLevel(skill, proto));
  let chosen: InstalledSkill[];
  if ("address" in what) {
    const match = ADDRESS.exec(what.address.trim());
    if (!match) throw new DemoError(`'${what.address}' is not an address of GitHub: give ${ADDRESS_HELP}`);
    const repository = `${match[1]}/${match[2]}`;
    chosen = ofLevel.filter((skill) => skill.source?.toLowerCase() === repository.toLowerCase() && skill.status !== "missing");
    if (!chosen.length) {
      throw new DemoError(`${proto === null ? "no global Skill" : "no Skill"} installed from ${repository}${proto === null ? "" : ` on ${proto}`}: see nebula skill list ${level}`);
    }
  } else {
    const skill = ofLevel.find((candidate) => candidate.name === what.name);
    if (!skill) {
      throw new DemoError(`${proto === null ? "no global Skill named" : "no Skill named"} '${what.name}'${proto === null ? "" : ` on ${proto}`}: see nebula skill list ${level}`);
    }
    if (skill.status === "unmanaged") {
      throw new DemoError(`${skill.name} was installed outside of nebula: it has no source to update from. Remove it, then install it with nebula skill add ${level}`);
    }
    chosen = [skill];
  }
  const modified = chosen.filter((skill) => skill.status === "modified").map((skill) => skill.name).sort();
  if (modified.length && !force) {
    const names = joinedNames(modified);
    throw new DemoError(
      `${names} ${modified.length === 1 ? "was" : "were"} modified in place since ${modified.length === 1 ? "it was" : "they were"} installed: updating would lose those changes. Overwrite them with nebula skill update ${level} --force`,
    );
  }
  const installed = new Date(now).toISOString().replace(/\.\d+Z$/, "Z");
  let output = "";
  for (const skill of chosen) {
    const commit = DEMO_SOURCES[skill.source!]!.commit;
    if (commit === skill.commit && skill.status === "tracked") {
      output += `${skill.name} is already up to date (${commit.slice(0, 12)})\n`;
      continue;
    }
    output += `Updated the Skill ${skill.name} ${proto === null ? "" : `of ${proto} `}from ${skill.commit!.slice(0, 12)} to ${commit.slice(0, 12)}\n`;
    // Copied again: as installed, and no longer committed as it is on disk.
    Object.assign(skill, { commit, status: "tracked", installed, committed: proto === null ? null : false });
  }
  return output;
}

/** nebula skill remove --global, or --proto. */
export function removeSkill(state: DemoState, name: string, proto: string | null): string {
  if (!state.skills.some((skill) => skill.name === name && atLevel(skill, proto))) {
    throw new DemoError(
      proto === null
        ? `no global Skill named '${name}': see nebula skill list --global`
        : `no Skill named '${name}' on ${proto}: see nebula skill list --proto ${proto}`,
    );
  }
  state.skills = state.skills.filter((skill) => !(skill.name === name && atLevel(skill, proto)));
  return proto === null ? `Removed the global Skill ${name}\n` : `Removed the Skill ${name} of ${proto}\n`;
}
