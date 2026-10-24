<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { Dices, Eye, EyeOff, LoaderCircle, Pencil, RefreshCw, Trash2, TriangleAlert } from "@lucide/vue";
import { toast } from "vue-sonner";
import type { Proto } from "../../../shared/protos";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import BlueprintCard from "@/components/variables/BlueprintCard.vue";
import VariableDialog from "@/components/variables/VariableDialog.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api";
import { type VariableRow, variableRows } from "@/lib/proto-data-tabs";
import { useActionsStore } from "@/stores/actions";
import { useBlueprintStore } from "@/stores/blueprint";
import { useEnvStore } from "@/stores/env";

// The variables of a Proto, Blueprint or not (spec #195, mockup Proto-variables): its .env, at the root of its folder. The
// values are hidden, and revealed one at a time, kept by this tab alone until it is left or read again. Each row tells the
// mode its Blueprint gives it (to provide, generated, default); a variable the Blueprint declares that the .env lacks comes
// after them, "Missing from .env", to set (after a pull maybe: nothing is written by itself). Add, edit, generate or remove
// a variable: the containers read it once recreated, so the tab says "Restart needed", and Nebula restarts nothing by
// itself. Beside them, the Blueprint of the Proto (ADR 0033): checked, exported from its state, or updated with the names
// of the .env.
const props = defineProps<{ proto: Proto }>();

const { t } = useI18n();
const id = useId();
const store = useEnvStore();
const blueprints = useBlueprintStore();
const actions = useActionsStore();
const name = computed(() => props.proto.name);
const env = computed(() => store.env(name.value));
const declared = computed(() => blueprints.blueprint(name.value)?.check?.blueprint ?? null);
const rows = computed(() => variableRows(env.value, declared.value));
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

/** The chip of the mode the Blueprint gives a variable. */
const MODES = { provide: "variables.modeProvide", generate: "variables.modeGenerate", default: "variables.modeDefault" } as const;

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

function edit(variable: string) {
  edited.value = variable;
  editing.value = true;
}

/** Sets a row: adds a variable the Blueprint declares that the .env lacks, else edits it. */
function set(row: VariableRow) {
  if (row.state === "missing") add(row.name);
  else edit(row.name);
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

/** What the value column shows: the value revealed, Empty, "not set", or dots. */
function shown(row: VariableRow): { text: string; tone: string; label?: string } {
  if (row.state === "missing") return { text: t("variables.notSet"), tone: "text-warn" };
  if (row.name in revealed.value) {
    const value = revealed.value[row.name] ?? "";
    return value === "" ? { text: t("variables.emptyValue"), tone: "text-faint italic" } : { text: value, tone: "text-ink select-all" };
  }
  if (row.state === "empty") return { text: t("variables.emptyValue"), tone: row.mode ? "text-warn" : "text-faint" };
  return { text: "••••••••••••", tone: "text-faint tracking-widest", label: t("variables.hidden") };
}

// A value shown before a change is no longer that of the .env.
watch(editing, (open) => {
  if (!open && edited.value !== null) delete revealed.value[edited.value];
});

onMounted(load);
watch(name, load);
</script>

<template>
  <div>
    <!-- One root: the tab is the child of a page transition. -->
    <TabColumns>
      <TabSection :id="`${id}-variables`" :title="t('variables.title')" count=".env">
        <template #action>
          <Button variant="ghost" size="icon" class="max-md:size-11" :aria-label="t('common.refresh')" :title="t('common.refresh')" @click="load"><RefreshCw /></Button>
          <Button class="max-md:h-11" :disabled="!env || busy" @click="add()">{{ t("variables.add") }}</Button>
        </template>

        <div
          v-if="env?.restart_needed"
          class="flex flex-wrap items-center gap-3 rounded-xl bg-warn-soft px-3.5 py-3 shadow-[inset_0_0_0_1px_var(--warn)]"
          role="status"
        >
          <p class="m-0 min-w-0 flex-[1_1_300px] text-[13px] leading-normal">{{ t("variables.restartNeeded") }}</p>
          <Button variant="outline" size="sm" class="max-md:h-11" :disabled="busy" @click="restart">{{ t("variables.restart", { name }) }}</Button>
        </div>

        <p v-if="store.error(name)" class="m-0 text-sm text-bad" role="alert">{{ store.error(name) }}</p>
        <div v-if="!env && !store.error(name)" class="grid gap-2"><Skeleton v-for="index in 3" :key="index" class="h-13 w-full" /></div>
        <p v-else-if="env && rows.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">{{ t("variables.empty") }}</p>
        <ul v-else-if="env" class="m-0 list-none border-b border-line p-0">
          <li v-for="row in rows" :key="row.name" class="flex min-h-13 flex-wrap items-center gap-x-3.5 gap-y-1.5 border-t border-line py-2">
            <span class="flex min-w-0 flex-[1_1_200px] flex-col gap-1.5">
              <span class="eq-mono text-sm wrap-anywhere text-ink">{{ row.name }}</span>
              <span v-if="row.mode || row.state === 'missing'" class="flex flex-wrap gap-1.5">
                <Badge v-if="row.mode" variant="highlight" class="h-5">{{ t(MODES[row.mode]) }}</Badge>
                <Badge v-if="row.state === 'missing'" variant="warn" class="h-5">{{ t("variables.missingFromEnv") }}</Badge>
              </span>
            </span>
            <span class="eq-mono min-w-0 flex-[1_1_200px] truncate" :class="shown(row).tone" :aria-label="shown(row).label" :title="row.name in revealed ? shown(row).text : undefined">
              {{ shown(row).text }}
            </span>
            <span class="flex justify-end gap-0.5 md:w-[150px]">
              <Button
                v-if="row.state === 'set'"
                variant="ghost"
                size="icon"
                class="max-md:size-11"
                :disabled="revealing === row.name"
                :aria-label="t(row.name in revealed ? 'variables.hide' : 'variables.reveal', { name: row.name })"
                :title="t(row.name in revealed ? 'variables.hide' : 'variables.reveal', { name: row.name })"
                @click="toggle(row.name)"
              >
                <LoaderCircle v-if="revealing === row.name" class="animate-spin" />
                <EyeOff v-else-if="row.name in revealed" />
                <Eye v-else />
              </Button>
              <Button
                v-if="row.state !== 'missing'"
                variant="ghost"
                size="icon"
                class="max-md:size-11"
                :disabled="busy"
                :aria-label="t('variables.generate', { name: row.name })"
                :title="t('variables.generate', { name: row.name })"
                @click="ask(row.name, 'generate')"
              >
                <Dices />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                class="max-md:size-11"
                :disabled="busy"
                :aria-label="t(row.state === 'missing' ? 'variables.setUnset' : 'variables.edit', { name: row.name })"
                :title="t(row.state === 'missing' ? 'variables.setUnset' : 'variables.edit', { name: row.name })"
                @click="set(row)"
              >
                <Pencil />
              </Button>
              <Button
                v-if="row.state !== 'missing'"
                variant="ghost"
                size="icon"
                class="hover:text-bad max-md:size-11"
                :disabled="busy"
                :aria-label="t('variables.remove', { name: row.name })"
                :title="t('variables.remove', { name: row.name })"
                @click="ask(row.name, 'remove')"
              >
                <Trash2 />
              </Button>
            </span>
          </li>
        </ul>

        <p class="m-0 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute">{{ t("variables.footnote") }}</p>
      </TabSection>

      <template #aside>
        <BlueprintCard :proto="name" />
      </template>
    </TabColumns>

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
      <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-bad" role="alert">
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
      <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-bad" role="alert">
        <TriangleAlert class="size-4" aria-hidden="true" />
        {{ t("variables.changed") }}
        <Button type="button" variant="outline" size="sm" @click="load"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
      </div>
    </ConfirmDialog>
  </div>
</template>
