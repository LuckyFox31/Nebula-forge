import { defineStore } from "pinia";
import { ref } from "vue";
import type { InstalledSkill, SkillList, SkillSource } from "../../shared/skills";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";

// The global Skills, as the nebula CLI lists them: read when the page opens, and again after each of
// their actions. A source is read on demand, to tick the Skills to install.
export const useSkillsStore = defineStore("skills", () => {
  // null until first read.
  const skills = ref<InstalledSkill[] | null>(null);
  const error = ref("");
  const loading = ref(false);
  const actions = useActionsStore();

  async function load() {
    loading.value = true;
    try {
      skills.value = (await api<SkillList>("/configurations/global/skills")).skills;
      error.value = "";
    } catch (caught) {
      error.value = errorMessage(caught);
    }
    loading.value = false;
  }

  /** The Skills of a repository of GitHub, or of a folder of it; throws with the message of the CLI. */
  async function inspect(address: string): Promise<SkillSource> {
    return (await api<{ source: SkillSource }>(`/configurations/skills/inspect?address=${encodeURIComponent(address)}`)).source;
  }

  /** Installs the ticked Skills of a source globally, then reads them again. Tells whether it succeeded. */
  async function install(address: string, names: string[]): Promise<boolean> {
    const succeeded = await actions.runOnSkills({ action: "skill-add", skills: names, source: address }, { address, skills: names });
    await load();
    return succeeded;
  }

  async function remove(name: string): Promise<boolean> {
    const succeeded = await actions.runOnSkills({ action: "skill-remove", skills: [name] });
    await load();
    return succeeded;
  }

  return { skills, error, loading, load, inspect, install, remove };
});
