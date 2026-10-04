import { defineStore } from "pinia";
import { ref } from "vue";
import type { InstalledSkill, SkillList, SkillSource } from "../../shared/skills";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";

/** The key of a level in the store: "" for the global Skills, else the name of the Proto. */
function levelKey(proto: string | null): string {
  return proto ?? "";
}

function levelPath(proto: string | null): string {
  return proto === null ? "/configurations/global/skills" : `/configurations/protos/${encodeURIComponent(proto)}/skills`;
}

// The Skills of each level, global (no Proto) or of a Proto, as the nebula CLI lists them: read when
// their tab opens, and again after each of their actions. A source is read on demand, to tick the
// Skills to install.
export const useSkillsStore = defineStore("skills", () => {
  // Absent until first read.
  const lists = ref<Record<string, InstalledSkill[]>>({});
  const errors = ref<Record<string, string>>({});
  const loadings = ref<Record<string, boolean>>({});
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

  async function load(proto: string | null) {
    const key = levelKey(proto);
    loadings.value[key] = true;
    try {
      lists.value[key] = (await api<SkillList>(levelPath(proto))).skills;
      errors.value[key] = "";
    } catch (caught) {
      errors.value[key] = errorMessage(caught);
    }
    loadings.value[key] = false;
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

  async function remove(proto: string | null, name: string): Promise<boolean> {
    const succeeded = await actions.runOnSkills({ action: "skill-remove", proto, skills: [name] });
    await load(proto);
    return succeeded;
  }

  return { skills, error, loading, load, inspect, install, remove };
});
