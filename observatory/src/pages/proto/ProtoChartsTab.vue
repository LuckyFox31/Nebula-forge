<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRouter } from "vue-router";
import { Info, LoaderCircle, Pencil, Plus, RefreshCw, Trash2, TriangleAlert } from "@lucide/vue";
import { actionKey } from "../../../shared/activity";
import { CHART_NAME, type ChartList, type ChartSummary, chartsPath } from "../../../shared/charts";
import type { Proto } from "../../../shared/protos";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";
import { useProtoCountsStore } from "@/stores/proto-counts";

// The Charts of a Proto (ADR 0034): drawings of Excalidraw in .nebula/charts of its folder, versioned with its code,
// that Nebula never commits. Each opens full screen; an unreadable one (invalid JSON, conflict markers of git) is told
// with its error, and never opened. A new one is created empty, under a name that follows the rules of a Proto. Each
// is renamed or removed, after a confirmation, over the Chart as listed: refused when it changed since, by its session
// maybe, and the list is then read again.
const props = defineProps<{ proto: Proto }>();

const { t } = useI18n();
const router = useRouter();
const id = useId();
const name = computed(() => props.proto.name);
const list = ref<ChartList | null>(null);
const error = ref<string | null>(null);
const newName = ref("");
const creating = ref(false);
const createError = ref<string | null>(null);
const actions = useActionsStore();
const counts = useProtoCountsStore();
const chosen = ref<ChartSummary | null>(null);
const renaming = ref(false);
const removing = ref(false);
const renamed = ref("");
const changed = ref(false);
const busy = computed(() => chosen.value !== null && actions.running(actionKey({ action: "chart-rename", proto: name.value, service: null, chart: chosen.value.name })));

const renameError = computed(() => {
  if (renamed.value === "" || renamed.value === chosen.value?.name) return "";
  if (!CHART_NAME.test(renamed.value)) return t("charts.invalidName");
  if (list.value?.charts.some((chart) => chart.name === renamed.value)) return t("charts.nameTaken");
  return "";
});

const nameError = computed(() => {
  if (newName.value === "") return "";
  if (!CHART_NAME.test(newName.value)) return t("charts.invalidName");
  if (list.value?.charts.some((chart) => chart.name === newName.value)) return t("charts.nameTaken");
  return "";
});

async function load() {
  error.value = null;
  try {
    list.value = (await api<{ charts: ChartList }>(chartsPath(name.value))).charts;
    // The count beside the tab follows the list.
    counts.noteCharts(name.value, list.value.charts.length);
  } catch (caught) {
    error.value = errorMessage(caught);
  }
}

async function create() {
  if (newName.value === "" || nameError.value) return;
  creating.value = true;
  createError.value = null;
  try {
    await api(chartsPath(name.value), { method: "POST", body: { name: newName.value } });
    await router.push({ name: "chart", params: { name: name.value, chart: newName.value } });
  } catch (caught) {
    createError.value = errorMessage(caught);
  } finally {
    creating.value = false;
  }
}

function ask(chart: ChartSummary, what: "rename" | "remove") {
  chosen.value = chart;
  changed.value = false;
  if (what === "rename") {
    renamed.value = chart.name;
    renaming.value = true;
  } else {
    removing.value = true;
  }
}

/** Renames or removes the chosen Chart, as it was listed; reads the list again once done, or once refused as changed. */
async function confirm(action: "chart-rename" | "chart-remove") {
  const chart = chosen.value;
  if (chart === null) return;
  if (action === "chart-rename" && (renamed.value === chart.name || renameError.value)) return;
  const target = { action, proto: name.value, chart: chart.name, ...(action === "chart-rename" ? { renamed: renamed.value } : {}) };
  if (await actions.runOnChart(target, { expect: chart.sha256 })) {
    renaming.value = false;
    removing.value = false;
    await load();
  } else if (actions.states[actionKey({ ...target, service: null })]?.changed) {
    changed.value = true;
    await load();
    chosen.value = list.value?.charts.find((listed) => listed.name === chart.name) ?? chart;
  }
}

onMounted(load);
watch(name, () => {
  list.value = null;
  void load();
});
</script>

<template>
  <div class="grid gap-4">
    <div class="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm" role="note">
      <Info class="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
      <p>{{ t("charts.note") }}</p>
    </div>

    <Card class="gap-2 py-4 card-elevated">
      <CardHeader class="flex flex-wrap items-start justify-between gap-2">
        <div class="grid gap-1">
          <CardTitle class="flex items-center gap-2"><component :is="ICONS.charts" class="size-4" aria-hidden="true" />{{ t("charts.title") }}</CardTitle>
          <CardDescription v-if="list" class="break-all font-mono text-xs">{{ list.folder }}</CardDescription>
        </div>
        <Button variant="outline" size="sm" @click="load"><RefreshCw />{{ t("common.refresh") }}</Button>
      </CardHeader>
      <CardContent class="grid gap-3">
        <form class="grid gap-1.5" @submit.prevent="create">
          <Label :for="`${id}-name`">{{ t("charts.newName") }}</Label>
          <div class="flex flex-wrap gap-2">
            <Input
              :id="`${id}-name`"
              v-model.trim="newName"
              class="max-w-xs flex-1 font-mono"
              :placeholder="t('charts.namePlaceholder')"
              autocomplete="off"
              autocapitalize="off"
              spellcheck="false"
              :aria-invalid="nameError ? true : undefined"
              :aria-describedby="`${id}-hint`"
            />
            <Button type="submit" size="sm" :disabled="!list || creating || newName === '' || !!nameError">
              <LoaderCircle v-if="creating" class="animate-spin" />
              <Plus v-else />{{ t("charts.create") }}
            </Button>
          </div>
          <p :id="`${id}-hint`" class="text-xs" :class="nameError ? 'text-destructive' : 'text-muted-foreground'">{{ nameError || t("charts.invalidName") }}</p>
          <p v-if="createError" class="text-sm text-destructive" role="alert">{{ createError }}</p>
        </form>

        <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>
        <div v-else-if="!list" class="grid gap-2">
          <Skeleton v-for="index in 3" :key="index" class="h-12 w-full" />
        </div>
        <div v-else-if="list.charts.length === 0" class="grid justify-items-center gap-2 py-8 text-center">
          <component :is="ICONS.charts" class="size-8 text-muted-foreground" aria-hidden="true" />
          <p class="max-w-md text-sm text-muted-foreground">{{ t("charts.empty") }}</p>
        </div>
        <ul v-else class="grid gap-2">
          <li v-for="chart in list.charts" :key="chart.name" class="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
            <div class="grid min-w-0 flex-1 gap-1">
              <span class="flex flex-wrap items-center gap-2">
                <span class="font-mono text-sm font-medium wrap-anywhere">{{ chart.name }}</span>
                <Badge v-if="chart.status === 'unreadable'" variant="outline" class="text-destructive"><TriangleAlert />{{ t("charts.unreadable") }}</Badge>
                <span class="text-xs text-muted-foreground">{{ formatBytes(chart.size) }}</span>
              </span>
              <span v-if="chart.status === 'unreadable'" class="text-xs text-destructive wrap-anywhere">
                {{ chart.line === null ? chart.error : t("charts.errorAt", { error: chart.error, line: chart.line }) }}
              </span>
              <span v-if="chart.status === 'unreadable'" class="text-xs text-muted-foreground">{{ t("charts.unreadableHint") }}</span>
            </div>
            <div class="flex items-center gap-1">
              <Button v-if="chart.status === 'readable'" as-child variant="outline" size="sm">
                <RouterLink :to="{ name: 'chart', params: { name, chart: chart.name } }" :aria-label="t('charts.open', { name: chart.name })">
                  <component :is="ICONS.charts" />{{ t("charts.openShort") }}
                </RouterLink>
              </Button>
              <Button variant="ghost" size="icon-sm" :aria-label="t('charts.rename', { name: chart.name })" :title="t('charts.rename', { name: chart.name })" @click="ask(chart, 'rename')"><Pencil /></Button>
              <Button variant="ghost" size="icon-sm" class="text-destructive hover:text-destructive" :aria-label="t('charts.remove', { name: chart.name })" :title="t('charts.remove', { name: chart.name })" @click="ask(chart, 'remove')"><Trash2 /></Button>
            </div>
          </li>
        </ul>
      </CardContent>
    </Card>

    <ConfirmDialog
      v-model:open="renaming"
      :title="t('charts.renameTitle', { name: chosen?.name ?? '' })"
      :description="t('charts.renameDescription', { proto: name })"
      :confirm="t('charts.renameConfirm')"
      :busy="busy"
      :disabled="renamed === '' || renamed === chosen?.name || !!renameError"
      @confirm="confirm('chart-rename')"
    >
      <template #icon><Pencil /></template>
      <div class="grid gap-1.5">
        <Label :for="`${id}-renamed`">{{ t("charts.renameLabel") }}</Label>
        <Input
          :id="`${id}-renamed`"
          v-model.trim="renamed"
          class="font-mono"
          autocomplete="off"
          autocapitalize="off"
          spellcheck="false"
          required
          :aria-invalid="renameError ? true : undefined"
          :aria-describedby="`${id}-renamed-hint`"
        />
        <p :id="`${id}-renamed-hint`" class="text-xs" :class="renameError ? 'text-destructive' : 'text-muted-foreground'">{{ renameError || t("charts.invalidName") }}</p>
      </div>
      <p v-if="changed" class="flex items-center gap-2 text-sm text-destructive" role="alert"><TriangleAlert class="size-4 shrink-0" aria-hidden="true" />{{ t("charts.changed") }}</p>
    </ConfirmDialog>

    <ConfirmDialog
      v-model:open="removing"
      destructive
      :title="t('charts.removeTitle', { name: chosen?.name ?? '' })"
      :description="t('charts.removeDescription', { proto: name })"
      :confirm="t('charts.removeConfirm')"
      :busy="busy"
      @confirm="confirm('chart-remove')"
    >
      <template #icon><Trash2 /></template>
      <p v-if="changed" class="flex items-center gap-2 text-sm text-destructive" role="alert"><TriangleAlert class="size-4 shrink-0" aria-hidden="true" />{{ t("charts.changed") }}</p>
    </ConfirmDialog>
  </div>
</template>
