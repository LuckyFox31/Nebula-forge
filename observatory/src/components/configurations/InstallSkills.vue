<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle } from "@lucide/vue";
import { GLOBAL_SKILLS } from "../../../shared/activity";
import type { SkillSource, SourceSkill } from "../../../shared/skills";
import SideCard from "@/components/proto-page/SideCard.vue";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";
import { useSkillsStore } from "@/stores/skills";

// Installs Skills from GitHub, global or on a Proto (spec #195, mockup Config and Proto-skills: the card
// beside the list): paste the address of a repository or of a folder of it, read its Skills at its
// current commit, tick some, install them in one action. A Skill that cannot be installed (invalid name,
// already there, a global one of that name) shows why, unticked.
const props = defineProps<{
  /** The Proto to install them on; null for the global Skills. */
  proto: string | null;
}>();

const { t } = useI18n();
const skills = useSkillsStore();
const actions = useActionsStore();
const busy = computed(() => actions.running(props.proto ?? GLOBAL_SKILLS));
const address = ref("");
// The address the source was read at: an installation uses it, even if the field changed since.
const readAddress = ref("");
const source = ref<SkillSource | null>(null);
const reading = ref(false);
const error = ref("");
const picked = ref<string[]>([]);
const present = (proto: string | null) => new Set((skills.skills(proto) ?? []).filter((skill) => skill.status !== "missing").map((skill) => skill.name));
const installed = computed(() => present(props.proto));
// On a Proto, the global Skills too: never the same name at both levels.
const global = computed(() => (props.proto === null ? new Set<string>() : present(null)));

/**
 * Why a Skill of the source cannot be ticked: its own error, a Skill of that name at the level, or on
 * a Proto a global one, which Claude Code would prefer. The CLI refuses a global one a Proto has.
 */
function refusal(skill: SourceSkill): string | null {
  if (skill.error) return skill.error;
  if (installed.value.has(skill.name)) return t(props.proto === null ? "skills.alreadyInstalled" : "skills.alreadyOnProto");
  return global.value.has(skill.name) ? t("skills.globalHasIt") : null;
}
const pickable = computed(() => (source.value?.skills ?? []).filter((skill) => refusal(skill) === null));
const all = computed(() => pickable.value.length > 0 && pickable.value.every((skill) => picked.value.includes(skill.name)));

async function read() {
  const typed = address.value.trim();
  if (!typed) return;
  reading.value = true;
  error.value = "";
  source.value = null;
  picked.value = [];
  try {
    source.value = await skills.inspect(typed);
    readAddress.value = typed;
    // A source of a single Skill: ticked already.
    if (pickable.value.length === 1) picked.value = [pickable.value[0]!.name];
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  reading.value = false;
}

function toggle(name: string, on: boolean | "indeterminate") {
  picked.value = on === true ? [...new Set([...picked.value, name])] : picked.value.filter((candidate) => candidate !== name);
}

function toggleAll(on: boolean | "indeterminate") {
  picked.value = on === true ? pickable.value.map((skill) => skill.name) : [];
}

async function install() {
  // In the order of the source, as listed.
  const names = (source.value?.skills ?? []).map((skill) => skill.name).filter((name) => picked.value.includes(name));
  if (names.length && (await skills.install(props.proto, readAddress.value, names))) picked.value = [];
}
</script>

<template>
  <SideCard :id="`install-skills-${proto ?? 'global'}`" :title="t(proto === null ? 'skills.installTitle' : 'skills.installProtoTitle')">
    <p class="m-0 text-[13px] leading-normal text-mute">{{ t(proto === null ? "skills.installDescription" : "skills.installProtoDescription") }}</p>
    <form class="flex gap-2" @submit.prevent="read">
      <Label :for="`skill-address-${proto ?? 'global'}`" class="sr-only">{{ t("skills.address") }}</Label>
      <Input
        :id="`skill-address-${proto ?? 'global'}`"
        v-model="address"
        type="text"
        inputmode="url"
        autocapitalize="none"
        autocomplete="off"
        spellcheck="false"
        :placeholder="t('skills.addressPlaceholder')"
        class="min-w-0 flex-1 max-md:h-11"
      />
      <Button type="submit" variant="outline" class="max-md:h-11" :disabled="reading || address.trim() === ''">
        <LoaderCircle v-if="reading" class="animate-spin" />
        {{ t("skills.read") }}
      </Button>
    </form>
    <p v-if="error" class="m-0 text-sm whitespace-pre-line text-bad" role="alert">{{ error }}</p>

    <fieldset v-if="source" class="m-0 flex min-w-0 flex-col gap-2 border-0 p-0">
      <legend class="mb-2 flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span class="eq-label">{{ t("skills.found", { n: source.skills.length }, source.skills.length) }}</span>
        <span class="font-mono text-[11px] text-faint wrap-anywhere">{{ source.source }}{{ source.ref ? `@${source.ref}` : "" }} · {{ source.commit.slice(0, 7) }}</span>
      </legend>
      <div v-if="pickable.length > 1" class="flex items-center gap-3 py-1">
        <Checkbox :id="`skill-all-${proto ?? 'global'}`" :model-value="all" @update:model-value="toggleAll" />
        <Label :for="`skill-all-${proto ?? 'global'}`" class="text-[13px] font-medium">{{ t("skills.all") }}</Label>
      </div>
      <ul class="m-0 max-h-96 list-none overflow-y-auto p-0">
        <li v-for="(skill, index) in source.skills" :key="skill.path" class="flex items-start gap-3 py-2.5" :class="{ 'border-t border-line': index > 0 }">
          <Checkbox
            :id="`skill-${proto ?? 'global'}-${skill.path}`"
            class="mt-0.5"
            :disabled="refusal(skill) !== null"
            :model-value="picked.includes(skill.name)"
            @update:model-value="(on) => toggle(skill.name, on)"
          />
          <Label :for="`skill-${proto ?? 'global'}-${skill.path}`" class="flex min-w-0 flex-1 flex-col items-start gap-1 font-normal">
            <span class="font-mono text-[13px] font-medium" :class="refusal(skill) !== null ? 'text-faint' : 'text-ink'">
              {{ skill.name }}<template v-if="installed.has(skill.name)"> · {{ t("skills.installed") }}</template>
            </span>
            <span v-if="skill.description" class="text-xs text-mute">{{ skill.description }}</span>
            <span v-if="skill.error" class="text-xs text-bad">{{ skill.error }}</span>
            <span v-else-if="global.has(skill.name) && !installed.has(skill.name)" class="text-xs text-warn">{{ t("skills.globalHasIt") }}</span>
          </Label>
        </li>
      </ul>
      <Button class="mt-1 max-md:h-11" :disabled="busy || picked.length === 0" @click="install">
        <LoaderCircle v-if="busy" class="animate-spin" />
        {{ proto === null ? t("skills.install", { n: picked.length }, picked.length) : t("skills.installOn", { proto }) }}
      </Button>
    </fieldset>
    <p class="m-0 text-xs text-faint">{{ t("skills.addressHint") }}</p>
  </SideCard>
</template>
