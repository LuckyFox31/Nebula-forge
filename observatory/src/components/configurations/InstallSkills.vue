<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { Download, LoaderCircle, Search } from "@lucide/vue";
import { GLOBAL_SKILLS } from "../../../shared/activity";
import type { SkillSource, SourceSkill } from "../../../shared/skills";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";
import { useSkillsStore } from "@/stores/skills";

// Installs Skills from GitHub, global or on a Proto: paste the address of a repository or of a folder
// of it, read its Skills at its current commit, tick some, install them in one action.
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
  <Card class="gap-4 card-elevated">
    <CardHeader>
      <CardTitle>{{ t("skills.installTitle") }}</CardTitle>
      <CardDescription>{{ t(proto === null ? "skills.installDescription" : "skills.installProtoDescription") }}</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-4">
      <form class="flex flex-col gap-2 sm:flex-row" @submit.prevent="read">
        <Label for="skill-address" class="sr-only">{{ t("skills.address") }}</Label>
        <Input
          id="skill-address"
          v-model="address"
          type="text"
          inputmode="url"
          autocapitalize="none"
          autocomplete="off"
          spellcheck="false"
          :placeholder="t('skills.addressPlaceholder')"
          class="font-mono text-sm sm:flex-1"
        />
        <Button type="submit" variant="outline" :disabled="reading || address.trim() === ''">
          <LoaderCircle v-if="reading" class="animate-spin" />
          <Search v-else />
          {{ t("skills.read") }}
        </Button>
      </form>
      <p class="-mt-2 text-xs text-muted-foreground">{{ t("skills.addressHint") }}</p>
      <p v-if="error" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ error }}</p>

      <fieldset v-if="source" class="grid gap-3">
        <legend class="mb-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <span class="font-medium">{{ t("skills.found", { n: source.skills.length }, source.skills.length) }}</span>
          <span class="font-mono text-xs text-muted-foreground">{{ source.source }}{{ source.ref ? `@${source.ref}` : "" }} · {{ source.commit.slice(0, 12) }}</span>
        </legend>
        <div v-if="pickable.length > 1" class="flex items-center gap-2">
          <Checkbox id="skill-all" :model-value="all" @update:model-value="toggleAll" />
          <Label for="skill-all" class="font-medium">{{ t("skills.all") }}</Label>
        </div>
        <ul class="grid max-h-96 gap-1 overflow-y-auto rounded-md border p-2">
          <li v-for="skill in source.skills" :key="skill.path" class="flex items-start gap-3 rounded-md p-2 hover:bg-muted/50">
            <Checkbox
              :id="`skill-${skill.path}`"
              class="mt-0.5"
              :disabled="refusal(skill) !== null"
              :model-value="picked.includes(skill.name)"
              @update:model-value="(on) => toggle(skill.name, on)"
            />
            <Label :for="`skill-${skill.path}`" class="grid min-w-0 flex-1 gap-0.5 font-normal" :class="{ 'opacity-60': refusal(skill) !== null }">
              <span class="flex flex-wrap items-center gap-2">
                <span class="font-mono text-sm font-medium">{{ skill.name }}</span>
                <Badge v-if="refusal(skill)" variant="outline" class="font-normal">{{ skill.error || !installed.has(skill.name) ? t("skills.cannotInstall") : t("skills.installed") }}</Badge>
              </span>
              <span v-if="skill.description" class="text-xs text-muted-foreground">{{ skill.description }}</span>
              <span v-if="skill.error" class="text-xs text-destructive">{{ skill.error }}</span>
              <span v-else-if="global.has(skill.name) && !installed.has(skill.name)" class="text-xs text-muted-foreground">{{ t("skills.globalHasIt") }}</span>
              <span class="font-mono text-[11px] text-muted-foreground/80 wrap-anywhere">{{ skill.path }}</span>
            </Label>
          </li>
        </ul>
        <div class="flex flex-wrap items-center justify-end gap-2">
          <Button :disabled="busy || picked.length === 0" @click="install">
            <LoaderCircle v-if="busy" class="animate-spin" />
            <Download v-else />
            {{ t("skills.install", { n: picked.length }, picked.length) }}
          </Button>
        </div>
      </fieldset>
    </CardContent>
  </Card>
</template>
