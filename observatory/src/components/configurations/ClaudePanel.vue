<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { FileText, Info, LoaderCircle, Lock, RefreshCw, Save, Settings2, TriangleAlert } from "@lucide/vue";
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
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useActionsStore } from "@/stores/actions";
import { useClaudeConfigStore } from "@/stores/claude-config";

// The configuration of Claude of a level (ADR 0021): its settings.json, by a form for the common settings
// (model, effort) or as JSON for the rest, checked before it is saved; and its CLAUDE.md. What Ansible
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
  <div class="grid gap-4">
    <div class="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm" role="note">
      <Info class="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
      <p>{{ t(proto === null ? "claudeConfig.everywhere" : "claudeConfig.onProto") }}</p>
    </div>

    <p v-if="store.error(proto) && !config" class="text-sm text-destructive" role="alert">{{ store.error(proto) }}</p>
    <template v-else-if="!config">
      <Skeleton class="h-72 w-full" />
      <Skeleton class="h-56 w-full" />
    </template>
    <template v-else>
      <Card class="gap-3 py-4 card-elevated">
        <CardHeader class="flex flex-wrap items-start justify-between gap-2">
          <div class="grid gap-1">
            <CardTitle class="flex items-center gap-2"><Settings2 class="size-4" aria-hidden="true" />{{ t("claudeConfig.settingsTitle") }}</CardTitle>
            <CardDescription class="break-all font-mono text-xs">{{ config.settings.path }}</CardDescription>
          </div>
          <Badge v-if="config.settings.committed !== null && config.settings.sha256 !== 'none'" variant="outline">
            {{ t(config.settings.committed ? "claudeConfig.committed" : "claudeConfig.notCommitted") }}
          </Badge>
        </CardHeader>
        <CardContent class="grid gap-4">
          <div class="flex items-center justify-between gap-4">
            <div class="grid gap-0.5">
              <Label :for="`${id}-advanced`">{{ t("claudeConfig.advanced") }}</Label>
              <p class="text-xs text-muted-foreground">{{ t("claudeConfig.advancedHint") }}</p>
            </div>
            <Switch :id="`${id}-advanced`" v-model="advanced" :disabled="config.settings.error !== null" />
          </div>

          <p v-if="config.settings.error" class="flex items-start gap-2 text-sm text-destructive" role="alert">
            <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {{ t("claudeConfig.unreadable", { error: config.settings.error }) }}
          </p>

          <div v-if="!advanced" class="grid gap-4 sm:grid-cols-2">
            <div class="grid min-w-0 content-start gap-1.5">
              <Label :for="`${id}-model`">{{ t("claudeConfig.model") }}</Label>
              <Select v-model="model">
                <SelectTrigger :id="`${id}-model`" class="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem :value="DEFAULT">{{ t("claudeConfig.defaultValue") }}</SelectItem>
                  <SelectItem v-for="choice in models" :key="choice" :value="choice">{{ choice }}</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div class="grid min-w-0 content-start gap-1.5">
              <Label :for="`${id}-effort`">{{ t("claudeConfig.effort") }}</Label>
              <Select v-model="effort">
                <SelectTrigger :id="`${id}-effort`" class="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem :value="DEFAULT">{{ t("claudeConfig.defaultValue") }}</SelectItem>
                  <SelectItem v-for="choice in EFFORTS" :key="choice" :value="choice">{{ t(`claudeConfig.efforts.${choice}`) }}</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
          <div v-else class="grid gap-1.5">
            <Label :for="`${id}-json`" class="sr-only">{{ t("claudeConfig.advanced") }}</Label>
            <Textarea
              :id="`${id}-json`"
              v-model="settingsDraft"
              rows="14"
              autocapitalize="none"
              spellcheck="false"
              class="font-mono text-sm"
              :aria-invalid="jsonError !== ''"
            />
            <p v-if="jsonError" class="text-sm text-destructive" role="alert">{{ jsonError }}</p>
          </div>

          <div v-for="[key, value] in managed" :key="key" class="flex flex-wrap items-center gap-2 rounded-md border bg-muted/40 px-3 py-2 text-sm">
            <Lock class="size-4 text-muted-foreground" aria-hidden="true" />
            <span class="font-mono">{{ key }}</span>
            <span class="font-mono text-muted-foreground">{{ JSON.stringify(value) }}</span>
            <Badge variant="secondary">{{ t("claudeConfig.managedByAnsible") }}</Badge>
            <span class="basis-full text-xs text-muted-foreground">{{ t(proto === null ? "claudeConfig.managedHint" : "claudeConfig.managedProtoHint") }}</span>
          </div>

          <div v-if="changed === 'config-settings'" class="flex flex-wrap items-center gap-2 text-sm text-destructive" role="alert">
            <TriangleAlert class="size-4" aria-hidden="true" />
            {{ t("claudeConfig.changed") }}
            <Button variant="outline" size="sm" @click="reload"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
          </div>
          <div class="flex justify-end">
            <Button :disabled="busy || !settingsDirty || jsonError !== '' || (!advanced && settings === null)" @click="save('config-settings')">
              <LoaderCircle v-if="busy" class="animate-spin" />
              <Save v-else />
              {{ t("claudeConfig.saveSettings") }}
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card class="gap-3 py-4 card-elevated">
        <CardHeader class="flex flex-wrap items-start justify-between gap-2">
          <div class="grid gap-1">
            <CardTitle class="flex items-center gap-2"><FileText class="size-4" aria-hidden="true" />CLAUDE.md</CardTitle>
            <CardDescription>{{ t(proto === null ? "claudeConfig.claudeMdDescription" : "claudeConfig.claudeMdProtoDescription") }}</CardDescription>
            <CardDescription class="break-all font-mono text-xs">{{ config.claude_md.path }}</CardDescription>
          </div>
          <Badge v-if="config.claude_md.committed !== null && config.claude_md.sha256 !== 'none'" variant="outline">
            {{ t(config.claude_md.committed ? "claudeConfig.committed" : "claudeConfig.notCommitted") }}
          </Badge>
        </CardHeader>
        <CardContent class="grid gap-4">
          <Label :for="`${id}-claude-md`" class="sr-only">CLAUDE.md</Label>
          <Textarea :id="`${id}-claude-md`" v-model="claudeMdDraft" rows="14" class="font-mono text-sm" :placeholder="t('claudeConfig.claudeMdPlaceholder')" />
          <div v-if="changed === 'config-claude-md'" class="flex flex-wrap items-center gap-2 text-sm text-destructive" role="alert">
            <TriangleAlert class="size-4" aria-hidden="true" />
            {{ t("claudeConfig.changed") }}
            <Button variant="outline" size="sm" @click="reload"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
          </div>
          <div class="flex justify-end">
            <Button :disabled="busy || !claudeMdDirty" @click="save('config-claude-md')">
              <LoaderCircle v-if="busy" class="animate-spin" />
              <Save v-else />
              {{ t("claudeConfig.saveClaudeMd") }}
            </Button>
          </div>
        </CardContent>
      </Card>

      <p class="text-xs text-muted-foreground">{{ t("claudeConfig.restartHint") }}</p>
    </template>
  </div>
</template>
