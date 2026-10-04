// Shared by the server and the interface: the Skills of Claude Code (ADR 0021), as the nebula CLI
// gives them (nebula skill --help).

/** A Skill found in a source by nebula skill inspect. */
export interface SourceSkill {
  /** From the header of its SKILL.md, else the name of its folder. */
  name: string;
  /** From the header of its SKILL.md; "" without one. */
  description: string;
  /** Its folder in the repository. */
  path: string;
  /** Why it cannot be installed (invalid or shared name...); null otherwise. */
  error: string | null;
}

/** What nebula skill inspect --json reads of a repository of GitHub, or of a folder of it. */
export interface SkillSource {
  /** owner/repository on GitHub. */
  source: string;
  /** The branch or tag of the address; null for its default branch. */
  ref: string | null;
  /** The folder of the address; null for the whole repository. */
  path: string | null;
  /** The commit it was read at: the one an installation freezes. */
  commit: string;
  skills: SourceSkill[];
}

/**
 * tracked: as installed; modified: changed in place since; missing: noted, but its folder is gone;
 * unmanaged: installed outside of Nebula (written by Claude, added with npx skills).
 */
export const SKILL_STATUSES = ["tracked", "modified", "missing", "unmanaged"] as const;
export type SkillStatus = (typeof SKILL_STATUSES)[number];

/** An installed Skill, as nebula skill list --json gives it. */
export interface InstalledSkill {
  /**
   * global: for every session of dev, the Nursery and the Pulsars included; proto: of a Proto, in its
   * repository, never committed by Nebula.
   */
  level: "global" | "proto";
  /** The Proto of a Skill of a Proto; null for a global one. */
  proto: string | null;
  name: string;
  description: string;
  status: SkillStatus;
  /** Where it was installed from, owner/repository; null when unmanaged. */
  source: string | null;
  ref: string | null;
  /** Its folder in the source; null when unmanaged. */
  path: string | null;
  /** The commit it is frozen at; null when unmanaged. */
  commit: string | null;
  /** When it was installed, in UTC; null when unmanaged. */
  installed: string | null;
  /**
   * Of a Proto: whether it is committed as it is on disk, which its Pulsars need, once pushed (ADR
   * 0018). null for a global one.
   */
  committed: boolean | null;
  /**
   * When checked (nebula skill list --check): the current commit of its source, at its ref; newer
   * when it differs from commit. null when not checked, unmanaged, missing, or its source unreadable.
   */
  latest: string | null;
  /** When checked: why its source cannot be read; null otherwise. */
  latest_error: string | null;
}

export interface SkillList {
  skills: InstalledSkill[];
}

/** The exit status of nebula skill update when a Skill was modified in place since installed. */
export const SKILL_MODIFIED_STATUS = 4;

/** Whether the check found a newer commit of the source of the Skill. */
export function hasNewer(skill: Pick<InstalledSkill, "commit" | "latest">): boolean {
  return skill.latest !== null && skill.commit !== null && skill.latest !== skill.commit;
}

/** The page of the Skill on GitHub, at the commit it is frozen at; null when unmanaged. */
export function skillUrl(skill: Pick<InstalledSkill, "source" | "commit" | "path">): string | null {
  if (!skill.source || !skill.commit) return null;
  return `https://github.com/${skill.source}/tree/${skill.commit}${skill.path && skill.path !== "." ? `/${skill.path}` : ""}`;
}
