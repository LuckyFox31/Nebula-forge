<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { Dices, Eye, EyeOff, Info, LoaderCircle, Pencil, Plus, RefreshCw, RotateCw, Trash2, TriangleAlert } from "@lucide/vue";
import { toast } from "vue-sonner";
import { declaredButUnset } from "../../../shared/blueprint";
import type { Proto } from "../../../shared/protos";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import BlueprintCard from "@/components/variables/BlueprintCard.vue";
import VariableDialog from "@/components/variables/VariableDialog.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ICONS } from "@/lib/icons";
import { errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";
import { useBlueprintStore } from "@/stores/blueprint";
import { useEnvStore } from "@/stores/env";

// The variables of a Proto, Blueprint or not: its .env, at the root of its folder. The values are hidden, and revealed
// one at a time, kept by this tab alone until it is left or read again. Add, edit, generate or remove a variable: the
// containers read it once recreated, so the tab says "Restart needed", and Nebula restarts nothing by itself. Below,
// the Blueprint of the Proto (ADR 0033): checked, exported from its state, or updated with the names of the .env. The
// variables it declares that the .env lacks or leaves empty are told here, after a pull maybe: nothing is written
// by itself.
const props = defineProps<{ proto: Proto }>();

const { t } = useI18n();
const store = useEnvStore();
const blueprints = useBlueprintStore();
const actions = useActionsStore();
const name = computed(() => props.proto.name);
const env = computed(() => store.env(name.value));
const declared = computed(() => blueprints.blueprint(name.value)?.check?.blueprint ?? null);
const declaredNames = computed(() => new Set(declared.value?.env.map((variable) => variable.name) ?? []));
const unset = computed(() => declaredButUnset(declared.value, env.value));
const preset = ref<string | undefined>(undefined);
const busy = computed(() => actions.running(name.value));
const revealed = ref<Record<string, string>>({});
const revealing = ref<string | null>(null);
const editing = ref(false);
const edited = ref<string | null>(null);
const chosen = ref<string | null>(null);
const generating = ref(false);
const removing = ref(false);
const changed = ref(false);

async function load() {
  revealed.value = {};
  changed.value = false;
  await Promise.all([store.load(name.value), blueprints.load(name.value)]);
}

async function toggle(variable: string) {
  if (variable in revealed.value) {
    delete revealed.value[variable];
    return;
  }
  revealing.value = variable;
  try {
    revealed.value[variable] = await store.reveal(name.value, variable);
  } catch (caught) {
    toast.error(t("variables.revealFailed", { name: variable }), { description: errorMessage(caught) });
  } finally {
    revealing.value = null;
  }
}

/** Restarts the Proto, when asked: its containers, recreated, read the .env. */
async function restart() {
  if (await actions.run(name.value, "restart")) await load();
}

function add(variable?: string) {
  edited.value = null;
  preset.value = variable;
  editing.value = true;
}

/** Sets a variable the Blueprint declares: adds it when the .env lacks it, else edits its empty value. */
function setUnset(variable: { name: string; missing: boolean }) {
  if (variable.missing) add(variable.name);
  else edit(variable.name);
}

function edit(variable: string) {
  edited.value = variable;
  editing.value = true;
}

function ask(variable: string, what: "generate" | "remove") {
  chosen.value = variable;
  changed.value = false;
  if (what === "generate") generating.value = true;
  else removing.value = true;
}

async function confirm(action: "env-generate" | "env-remove") {
  if (chosen.value === null) return;
  const outcome = await store.change(name.value, action, chosen.value);
  if (outcome === "succeeded") {
    delete revealed.value[chosen.value];
    generating.value = false;
    removing.value = false;
  } else if (outcome === "changed") {
    changed.value = true;
  }
}

// A value shown before a change is no longer that of the .env.
watch(editing, (open) => {
  if (!open && edited.value !== null) delete revealed.value[edited.value];
});

onMounted(load);
watch(name, load);
</script>

<template>
  <div class="grid gap-4">
    <div class="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm" role="note">
      <Info class="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
      <div class="grid gap-1">
        <p>{{ t("variables.note") }}</p>
        <p class="text-muted-foreground">{{ t("variables.masked") }}</p>
      </div>
    </div>

    <div v-if="env?.restart_needed" class="flex flex-wrap items-center gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm" role="status">
      <TriangleAlert class="size-4 shrink-0 text-warning" aria-hidden="true" />
      <p class="min-w-0 flex-1">{{ t("variables.restartNeeded") }}</p>
      <Button variant="outline" size="sm" :disabled="busy" @click="restart">
        <RotateCw />{{ t("variables.restart", { name }) }}
      </Button>
    </div>

    <Card class="gap-2 py-4 card-elevated">
      <CardHeader class="flex flex-wrap items-start justify-between gap-2">
        <div class="grid gap-1">
          <CardTitle class="flex items-center gap-2"><component :is="ICONS.variables" class="size-4" aria-hidden="true" />{{ t("variables.title") }}</CardTitle>
          <CardDescription v-if="env" class="break-all font-mono text-xs">{{ env.path }}</CardDescription>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" @click="load"><RefreshCw />{{ t("common.refresh") }}</Button>
          <Button size="sm" :disabled="!env || busy" @click="add()"><Plus />{{ t("variables.add") }}</Button>
        </div>
      </CardHeader>
      <CardContent class="grid gap-3">
        <p v-if="store.error(name)" class="text-sm text-destructive" role="alert">{{ store.error(name) }}</p>
        <div v-if="!env && !store.error(name)" class="grid gap-2">
          <Skeleton v-for="index in 3" :key="index" class="h-12 w-full" />
        </div>
        <div v-else-if="env && env.variables.length === 0" class="grid justify-items-center gap-2 py-8 text-center">
          <component :is="ICONS.variables" class="size-8 text-muted-foreground" aria-hidden="true" />
          <p class="max-w-md text-sm text-muted-foreground">{{ t("variables.empty") }}</p>
        </div>
        <ul v-else-if="env" class="grid gap-2">
          <li v-for="variable in env.variables" :key="variable.name" class="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
            <div class="grid min-w-0 flex-1 gap-1">
              <span class="flex flex-wrap items-center gap-2">
                <span class="font-mono text-sm font-medium wrap-anywhere">{{ variable.name }}</span>
                <Badge v-if="declaredNames.has(variable.name)" variant="outline" class="text-muted-foreground">{{ t("variables.inBlueprint") }}</Badge>
              </span>
              <span v-if="variable.name in revealed" class="font-mono text-xs wrap-anywhere select-all" :class="revealed[variable.name] === '' ? 'text-muted-foreground italic' : ''">
                {{ revealed[variable.name] === "" ? t("variables.emptyValue") : revealed[variable.name] }}
              </span>
              <Badge v-else-if="variable.empty" variant="outline" class="justify-self-start text-muted-foreground">{{ t("variables.emptyValue") }}</Badge>
              <span v-else class="font-mono text-xs tracking-widest text-muted-foreground" :aria-label="t('variables.hidden')">••••••••</span>
            </div>
            <div class="flex gap-1">
              <Button
                v-if="!variable.empty"
                variant="ghost"
                size="icon-sm"
                :disabled="revealing === variable.name"
                :aria-label="t(variable.name in revealed ? 'variables.hide' : 'variables.reveal', { name: variable.name })"
                :title="t(variable.name in revealed ? 'variables.hide' : 'variables.reveal', { name: variable.name })"
                @click="toggle(variable.name)"
              >
                <LoaderCircle v-if="revealing === variable.name" class="animate-spin" />
                <EyeOff v-else-if="variable.name in revealed" />
                <Eye v-else />
              </Button>
              <Button variant="ghost" size="icon-sm" :disabled="busy" :aria-label="t('variables.edit', { name: variable.name })" :title="t('variables.edit', { name: variable.name })" @click="edit(variable.name)"><Pencil /></Button>
              <Button variant="ghost" size="icon-sm" :disabled="busy" :aria-label="t('variables.generate', { name: variable.name })" :title="t('variables.generate', { name: variable.name })" @click="ask(variable.name, 'generate')"><Dices /></Button>
              <Button variant="ghost" size="icon-sm" class="text-destructive hover:text-destructive" :disabled="busy" :aria-label="t('variables.remove', { name: variable.name })" @click="ask(variable.name, 'remove')"><Trash2 /></Button>
            </div>
          </li>
        </ul>
      </CardContent>
    </Card>

    <Card v-if="unset.length" class="gap-2 border-warning/40 py-4" role="status">
      <CardHeader>
        <CardTitle class="flex items-center gap-2"><TriangleAlert class="size-4 text-warning" aria-hidden="true" />{{ t("variables.unsetTitle") }}</CardTitle>
        <CardDescription>{{ t("variables.unsetDescription") }}</CardDescription>
      </CardHeader>
      <CardContent>
        <ul class="grid gap-2">
          <li v-for="variable in unset" :key="variable.name" class="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
            <span class="flex flex-wrap items-center gap-2">
              <span class="font-mono text-sm font-medium wrap-anywhere">{{ variable.name }}</span>
              <Badge variant="outline" class="text-warning">{{ variable.missing ? t("variables.missing") : t("variables.emptyValue") }}</Badge>
            </span>
            <Button variant="outline" size="sm" :disabled="!env || busy" @click="setUnset(variable)"><Pencil />{{ t("variables.setUnset", { name: variable.name }) }}</Button>
          </li>
        </ul>
      </CardContent>
    </Card>

    <BlueprintCard :proto="name" />

    <VariableDialog v-model:open="editing" :proto="name" :variable="edited" :preset="preset" />

    <ConfirmDialog
      v-model:open="generating"
      :title="t('variables.generateTitle', { name: chosen ?? '' })"
      :description="t('variables.generateDescription')"
      :confirm="t('variables.generateConfirm')"
      :busy="busy"
      @confirm="confirm('env-generate')"
    >
      <template #icon><Dices /></template>
      <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-destructive" role="alert">
        <TriangleAlert class="size-4" aria-hidden="true" />
        {{ t("variables.changed") }}
        <Button type="button" variant="outline" size="sm" @click="load"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
      </div>
    </ConfirmDialog>

    <ConfirmDialog
      v-model:open="removing"
      destructive
      :title="t('variables.removeTitle', { name: chosen ?? '' })"
      :description="t('variables.removeDescription', { proto: name })"
      :confirm="t('variables.removeConfirm')"
      :busy="busy"
      @confirm="confirm('env-remove')"
    >
      <template #icon><Trash2 /></template>
      <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-destructive" role="alert">
        <TriangleAlert class="size-4" aria-hidden="true" />
        {{ t("variables.changed") }}
        <Button type="button" variant="outline" size="sm" @click="load"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
      </div>
    </ConfirmDialog>
  </div>
</template>
