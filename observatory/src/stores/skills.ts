import { defineStore } from "pinia";
import { ref } from "vue";
import type { InstalledSkill, SkillList, SkillSource } from "../../shared/skills";
import { actionKey, skillUpdateAction } from "../../shared/activity";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";

/** How an update ended: refused as modified when a Skill was changed in place since the list was read. */
export type UpdateOutcome = "succeeded" | "modified" | "failed";

/** The key of a level in the store: "" for the global Skills, else the name of the Proto. */
function levelKey(proto: string | null): string {
  return proto ?? "";
}

function levelPath(proto: string | null): string {
  return proto === null ? "/configurations/global/skills" : `/configurations/protos/${encodeURIComponent(proto)}/skills`;
}

// The Skills of each level, global (no Proto) or of a Proto, as the nebula CLI lists them: read when
// their tab opens, and again after each of their actions. A source is read on demand, to tick the
// Skills to install. The newer commits of the sources are checked on demand too, never by a timer:
// once asked for a level, each reading of it checks them again.
export const useSkillsStore = defineStore("skills", () => {
  // Absent until first read.
  const lists = ref<Record<string, InstalledSkill[]>>({});
  const errors = ref<Record<string, string>>({});
  const loadings = ref<Record<string, boolean>>({});
  const checked = ref<Record<string, boolean>>({});
  const actions = useActionsStore();

  /** The Skills of a level; null until first read. */
  function skills(proto: string | null): InstalledSkill[] | null {
    return lists.value[levelKey(proto)] ?? null;
  }

  function error(proto: string | null): string {
    return errors.value[levelKey(proto)] ?? "";
  }

  function loading(proto: string | null): boolean {
    return loadings.value[levelKey(proto)] ?? false;
  }

  /** Whether the newer commits of the sources of the level were asked for. */
  function checking(proto: string | null): boolean {
    return checked.value[levelKey(proto)] ?? false;
  }

  async function load(proto: string | null) {
    const key = levelKey(proto);
    loadings.value[key] = true;
    try {
      lists.value[key] = (await api<SkillList>(`${levelPath(proto)}${checking(proto) ? "?check=1" : ""}`)).skills;
      errors.value[key] = "";
    } catch (caught) {
      errors.value[key] = errorMessage(caught);
    }
    loadings.value[key] = false;
  }

  /** Reads a level never read nor being read: the counts of a page, beside the panel that reads it itself. */
  function ensure(proto: string | null) {
    const key = levelKey(proto);
    if (!(key in lists.value) && !loadings.value[key]) void load(proto);
  }

  /** The Skills of a repository of GitHub, or of a folder of it; throws with the message of the CLI. */
  async function inspect(address: string): Promise<SkillSource> {
    return (await api<{ source: SkillSource }>(`/configurations/skills/inspect?address=${encodeURIComponent(address)}`)).source;
  }

  /** Installs the ticked Skills of a source at a level, then reads them again. Tells whether it succeeded. */
  async function install(proto: string | null, address: string, names: string[]): Promise<boolean> {
    const succeeded = await actions.runOnSkills({ action: "skill-add", proto, skills: names, source: address }, { address, skills: names });
    await load(proto);
    return succeeded;
  }

  /** Reads the Skills of the level with the current commit of each source, on GitHub. */
  async function check(proto: string | null) {
    checked.value[levelKey(proto)] = true;
    await load(proto);
  }

  /**
   * Updates a Skill at the current commit of its source, or every Skill of the level from a source;
   * force overwrites the changes made in place. Tells whether it succeeded, or was refused because a
   * Skill was modified in place since the list was read.
   */
  async function update(proto: string | null, what: { name: string } | { source: string }, force: boolean): Promise<UpdateOutcome> {
    const target = { action: skillUpdateAction(force), proto, ...("name" in what ? { skills: [what.name] } : { source: what.source }) };
    const succeeded = await actions.runOnSkills(target, "name" in what ? { force } : { source: what.source, force });
    await load(proto);
    if (succeeded) return "succeeded";
    return actions.states[actionKey({ ...target, service: null })]?.modified ? "modified" : "failed";
  }

  async function remove(proto: string | null, name: string): Promise<boolean> {
    const succeeded = await actions.runOnSkills({ action: "skill-remove", proto, skills: [name] });
    await load(proto);
    return succeeded;
  }

  return { skills, error, loading, checking, load, ensure, inspect, install, check, update, remove };
});
