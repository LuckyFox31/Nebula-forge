<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, Lock, RefreshCw, TriangleAlert } from "@lucide/vue";
import { type ConfigAction, actionKey } from "../../../shared/activity";
import {
  changedManaged,
  EFFORTS,
  MODELS,
  parseSettings,
  settingsText,
  stringSetting,
  withChoices,
} from "../../../shared/claude-config";
import RestartSessions from "@/components/configurations/RestartSessions.vue";
import { MonoLabel } from "@/components/equinox";
import SideCard from "@/components/proto-page/SideCard.vue";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useActionsStore } from "@/stores/actions";
import { useClaudeConfigStore } from "@/stores/claude-config";

// The configuration of Claude of a level (ADR 0021, spec #195, mockup Config-claude and Proto-claude): its
// CLAUDE.md on the left; on the right its settings.json, by a form for the common settings (model, effort
// in segments) or as JSON for the rest ("Advanced JSON"), checked before it is saved, then the sessions to
// restart. What Ansible
// enforces (permissions.defaultMode) shows locked. Each save expects the file as it was read: changed
// meanwhile, by Claude or by hand, it is refused, and the file can be read again. The sessions read it once
// restarted: each shows "Restart needed" until then, and nothing restarts by itself. Global: for every
// session, the Pulsars included. Of a Proto: in its repository, never committed by Nebula.
const props = defineProps<{
  /** The Proto of the configuration; null for the global one. */
  proto: string | null;
}>();

const { t } = useI18n();
const id = useId();
const store = useClaudeConfigStore();
const actions = useActionsStore();
const config = computed(() => store.config(props.proto));
const busy = computed(() => actions.running(actionKey({ action: "config-settings", proto: props.proto, service: null })));

// The default of Claude Code: the key left out of the file. A Select item cannot take "" as its value.
const DEFAULT = "default";

const advanced = ref(false);
const model = ref(DEFAULT);
const effort = ref(DEFAULT);
const settingsDraft = ref("");
const claudeMdDraft = ref("");
// The file a save found changed since it was read: its editor keeps its text, and offers to read it again.
const changed = ref<ConfigAction | null>(null);

/** The settings as read, when they are a JSON object: the form edits them. */
const settings = computed(() => (config.value ? parseSettings(config.value.settings.text) : null));
const models = computed(() => {
  const current = settings.value ? stringSetting(settings.value, "model") : "";
  return current && !(MODELS as readonly string[]).includes(current) ? [...MODELS, current] : [...MODELS];
});

/** Fills the editor of the settings from the file as read. */
function resetSettings() {
  const read = config.value;
  if (!read) return;
  model.value = (settings.value && stringSetting(settings.value, "model")) || DEFAULT;
  effort.value = (settings.value && stringSetting(settings.value, "effortLevel")) || DEFAULT;
  settingsDraft.value = read.settings.text;
  // Settings that are no JSON object can only be fixed as JSON.
  if (read.settings.error) advanced.value = true;
}

function resetClaudeMd() {
  if (config.value) claudeMdDraft.value = config.value.claude_md.text;
}

function reset() {
  resetSettings();
  resetClaudeMd();
}

// Each editor follows its own file: saving one keeps what is typed in the other.
watch(() => config.value?.settings.sha256, resetSettings);
watch(() => config.value?.claude_md.sha256, resetClaudeMd);

/** The text the form gives: the settings as read, with its choices. */
const formText = computed(() =>
  settings.value
    ? settingsText(withChoices(settings.value, { model: model.value === DEFAULT ? "" : model.value, effortLevel: effort.value === DEFAULT ? "" : effort.value }))
    : "",
);

/** Why the JSON cannot be saved, checked as the CLI checks it; "" when it can. */
const jsonError = computed(() => {
  if (!advanced.value || !config.value) return "";
  const draft = parseSettings(settingsDraft.value);
  if (draft === null || settingsDraft.value.trim() === "") return t("claudeConfig.invalidJson");
  const managed = changedManaged(draft, settings.value ?? {}, config.value);
  return managed.length ? t(props.proto === null ? "claudeConfig.managedChanged" : "claudeConfig.managedOnProto", { key: managed.join(", ") }) : "";
});

const settingsDirty = computed(() =>
  advanced.value ? settingsDraft.value !== config.value?.settings.text : settings.value !== null && formText.value !== settingsText(settings.value),
);
const claudeMdDirty = computed(() => claudeMdDraft.value !== config.value?.claude_md.text);

/** The choices of effort, in segments: the default of Claude Code first. */
const efforts = computed(() => [DEFAULT, ...EFFORTS]);

/** The value Ansible enforces for every session, shown locked. */
const managed = computed(() => Object.entries(config.value?.managed ?? {}));

async function save(action: ConfigAction) {
  const text = action === "config-claude-md" ? claudeMdDraft.value : advanced.value ? settingsDraft.value : formText.value;
  changed.value = null;
  const outcome = await store.save(props.proto, action, text);
  if (outcome === "changed") changed.value = action;
}

/** Reads the files again, dropping what was typed: after a save refused because one changed meanwhile. */
async function reload() {
  changed.value = null;
  await store.load(props.proto);
  reset();
}

onMounted(async () => {
  await store.load(props.proto);
  reset();
});
</script>

<template>
  <p v-if="store.error(proto) && !config" class="m-0 text-sm text-bad" role="alert">{{ store.error(proto) }}</p>
  <TabColumns v-else-if="!config">
    <Skeleton class="h-[440px] w-full" />
    <template #aside><Skeleton class="h-72 w-full" /></template>
  </TabColumns>
  <TabColumns v-else>
    <TabSection :id="`${id}-claude-md-title`" title="CLAUDE.md">
      <template #meta>
        <span class="normal-case tracking-normal wrap-anywhere">{{ config.claude_md.path }}</span>
      </template>
      <template #action>
        <Badge v-if="config.claude_md.committed !== null && config.claude_md.sha256 !== 'none'" :variant="config.claude_md.committed ? 'outline' : 'warn'">
          {{ t(config.claude_md.committed ? "claudeConfig.committed" : "claudeConfig.notCommittedShort") }}
        </Badge>
        <Button class="max-md:h-11" :disabled="busy || !claudeMdDirty" @click="save('config-claude-md')">
          <LoaderCircle v-if="busy" class="animate-spin" />
          {{ t("claudeConfig.saveClaudeMd") }}
        </Button>
      </template>
      <p class="m-0 text-[13px] text-mute">{{ t(proto === null ? "claudeConfig.claudeMdDescription" : "claudeConfig.claudeMdProtoDescription") }}</p>
      <Label :for="`${id}-claude-md`" class="sr-only">CLAUDE.md</Label>
      <Textarea
        :id="`${id}-claude-md`"
        v-model="claudeMdDraft"
        class="h-[320px] resize-y p-3.5 font-mono text-[13px] leading-relaxed md:h-[440px]"
        :placeholder="t('claudeConfig.claudeMdPlaceholder')"
      />
      <div v-if="changed === 'config-claude-md'" class="flex flex-wrap items-center gap-2 text-sm text-bad" role="alert">
        <TriangleAlert class="size-4" aria-hidden="true" />
        {{ t("claudeConfig.changed") }}
        <Button variant="outline" size="sm" @click="reload"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
      </div>
    </TabSection>

    <template #aside>
      <SideCard :id="`${id}-settings`" :title="t('claudeConfig.settingsTitle')">
        <template #aside>
          <span class="font-mono text-xs text-faint">{{ proto === null ? "settings.json" : ".claude/settings.json" }}</span>
        </template>
        <Badge v-if="config.settings.committed !== null && config.settings.sha256 !== 'none'" class="self-start" :variant="config.settings.committed ? 'outline' : 'warn'">
          {{ t(config.settings.committed ? "claudeConfig.committed" : "claudeConfig.notCommittedShort") }}
        </Badge>
        <p v-if="config.settings.error" class="m-0 flex items-start gap-2 text-sm text-bad" role="alert">
          <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {{ t("claudeConfig.unreadable", { error: config.settings.error }) }}
        </p>

        <template v-if="!advanced">
          <MonoLabel as="label" :for="`${id}-model`">{{ t("claudeConfig.model") }}</MonoLabel>
          <Select v-model="model">
            <SelectTrigger :id="`${id}-model`" class="w-full max-md:h-11"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem :value="DEFAULT">{{ t("claudeConfig.defaultValue") }}</SelectItem>
              <SelectItem v-for="choice in models" :key="choice" :value="choice">{{ choice }}</SelectItem>
            </SelectContent>
          </Select>
          <MonoLabel :id="`${id}-effort`">{{ t("claudeConfig.effort") }}</MonoLabel>
          <ToggleGroup
            type="single"
            class="flex-wrap justify-start"
            :model-value="effort"
            :aria-labelledby="`${id}-effort`"
            @update:model-value="(value) => value && (effort = String(value))"
          >
            <ToggleGroupItem v-for="choice in efforts" :key="choice" :value="choice" class="min-h-11 sm:min-h-0">
              {{ choice === DEFAULT ? t("claudeConfig.defaultShort") : t(`claudeConfig.efforts.${choice}`) }}
            </ToggleGroupItem>
          </ToggleGroup>
        </template>
        <template v-else>
          <Label :for="`${id}-json`" class="sr-only">{{ t("claudeConfig.advanced") }}</Label>
          <p class="m-0 text-xs text-faint">{{ t("claudeConfig.advancedHint") }}</p>
          <Textarea
            :id="`${id}-json`"
            v-model="settingsDraft"
            rows="14"
            autocapitalize="none"
            spellcheck="false"
            class="font-mono text-[13px]"
            :aria-invalid="jsonError !== ''"
          />
          <p v-if="jsonError" class="m-0 text-sm text-bad" role="alert">{{ jsonError }}</p>
        </template>

        <div v-for="[key, value] in managed" :key="key" class="flex items-start gap-2.5 rounded-xl bg-raise-2 p-3">
          <Lock class="mt-0.5 size-4 shrink-0 text-faint" aria-hidden="true" />
          <span class="flex min-w-0 flex-col gap-1">
            <span class="text-[13px] wrap-anywhere"><span class="font-mono">{{ key }}</span> · {{ typeof value === "string" ? value : JSON.stringify(value) }}</span>
            <span class="text-xs font-medium text-mute">{{ t("claudeConfig.managedByAnsible") }}</span>
            <span class="text-xs text-faint">{{ t(proto === null ? "claudeConfig.managedHint" : "claudeConfig.managedProtoHint") }}</span>
          </span>
        </div>

        <div v-if="changed === 'config-settings'" class="flex flex-wrap items-center gap-2 text-sm text-bad" role="alert">
          <TriangleAlert class="size-4" aria-hidden="true" />
          {{ t("claudeConfig.changed") }}
          <Button variant="outline" size="sm" @click="reload"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
        </div>
        <div class="flex gap-2">
          <Button
            variant="outline"
            class="flex-1 max-md:h-11"
            :aria-pressed="advanced"
            :disabled="config.settings.error !== null"
            @click="advanced = !advanced"
          >
            {{ t("claudeConfig.advanced") }}
          </Button>
          <Button class="flex-1 max-md:h-11" :disabled="busy || !settingsDirty || jsonError !== '' || (!advanced && settings === null)" @click="save('config-settings')">
            <LoaderCircle v-if="busy" class="animate-spin" />
            {{ t("claudeConfig.saveSettings") }}
          </Button>
        </div>
      </SideCard>
      <RestartSessions :proto="proto" />
    </template>
  </TabColumns>
</template>
