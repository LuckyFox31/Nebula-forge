<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRouter } from "vue-router";
import { LoaderCircle, Pencil, RefreshCw, Trash2, TriangleAlert } from "@lucide/vue";
import { actionKey } from "../../../shared/activity";
import { CHART_NAME, type ChartList, type ChartSummary, chartsPath } from "../../../shared/charts";
import type { Proto } from "../../../shared/protos";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { chartSketch } from "@/lib/proto-data-tabs";
import { useActionsStore } from "@/stores/actions";
import { useProtoCountsStore } from "@/stores/proto-counts";

// The Charts of a Proto (ADR 0034, spec #195, mockup Proto-charts): drawings of Excalidraw in .nebula/charts of its
// folder, versioned with its code, that Nebula never commits, as a grid of cards. Each opens full screen from its card;
// Nebula reads no Chart to list them, so the card shows a drawing picked by its name, not the Chart itself. An unreadable
// one (invalid JSON, conflict markers of git) is told with its error, outlined in warn, and never opened. A new one is
// created empty, under a name that follows the rules of a Proto. Each is renamed or removed, after a confirmation, over
// the Chart as listed: refused when it changed since, by its session maybe, and the list is then read again.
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
  <div>
    <!-- One root: the tab is the child of a page transition. -->
    <TabSection :id="`${id}-charts`" :title="t('charts.title')" count=".nebula/charts">
      <template #action>
        <form class="flex flex-wrap items-center gap-2 max-sm:w-full" @submit.prevent="create">
          <Input
            :id="`${id}-name`"
            v-model.trim="newName"
            class="w-50 font-mono max-sm:flex-1 max-md:h-11"
            :placeholder="t('charts.namePlaceholder')"
            :aria-label="t('charts.newName')"
            autocomplete="off"
            autocapitalize="off"
            spellcheck="false"
            :aria-invalid="nameError ? true : undefined"
            :aria-describedby="`${id}-hint`"
          />
          <Button type="submit" class="max-md:h-11" :disabled="!list || creating || newName === '' || !!nameError">
            <LoaderCircle v-if="creating" class="animate-spin" aria-hidden="true" />
            {{ t("charts.create") }}
          </Button>
          <Button type="button" variant="ghost" size="icon" class="max-md:size-11" :aria-label="t('common.refresh')" :title="t('common.refresh')" @click="load">
            <RefreshCw />
          </Button>
        </form>
      </template>
      <p :id="`${id}-hint`" class="m-0 text-xs" :class="nameError ? 'text-bad' : 'sr-only'">{{ nameError || t("charts.invalidName") }}</p>
      <p v-if="createError" class="m-0 text-sm text-bad" role="alert">{{ createError }}</p>

      <p v-if="error" class="m-0 text-sm text-bad" role="alert">{{ error }}</p>
      <div v-else-if="!list" class="grid grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-5">
        <Skeleton v-for="index in 3" :key="index" class="h-60 rounded-card" />
      </div>
      <p v-else-if="list.charts.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">{{ t("charts.empty") }}</p>
      <ul v-else class="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-5 p-0">
        <li
          v-for="chart in list.charts"
          :key="chart.name"
          class="flex min-w-0 flex-col gap-3 rounded-card bg-raise p-3.5"
          :class="chart.status === 'unreadable' ? 'shadow-[inset_0_0_0_1px_var(--warn)]' : 'shadow-[inset_0_0_0_1px_var(--line)]'"
        >
          <RouterLink
            v-if="chart.status === 'readable'"
            :to="{ name: 'chart', params: { name, chart: chart.name } }"
            class="grid h-[150px] place-items-center overflow-hidden rounded-xl bg-raise-2 shadow-[inset_0_0_0_1px_var(--line)] hover:bg-nav-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-highlight"
            :aria-label="t('charts.open', { name: chart.name })"
          >
            <!-- A drawing picked by the name of the Chart: Nebula reads no Chart to list them. -->
            <svg width="220" height="120" viewBox="0 0 220 120" fill="none" stroke-width="1.6" stroke-linecap="round" class="max-w-full stroke-mute" aria-hidden="true">
              <template v-if="chartSketch(chart.name) === 0">
                <rect x="10" y="44" width="54" height="32" rx="6" />
                <rect x="86" y="14" width="54" height="32" rx="6" />
                <rect x="86" y="74" width="54" height="32" rx="6" />
                <rect x="160" y="44" width="50" height="32" rx="16" class="stroke-highlight" />
                <path d="M64 60h22M113 46v28M140 30l20 20M140 90l20-20" />
              </template>
              <template v-else-if="chartSketch(chart.name) === 1">
                <circle cx="24" cy="60" r="12" />
                <rect x="56" y="46" width="44" height="28" rx="5" />
                <path d="M120 60l16-16 16 16-16 16z" />
                <rect x="172" y="46" width="40" height="28" rx="5" class="stroke-highlight" />
                <path d="M36 60h20M100 60h20M152 60h20" />
              </template>
              <template v-else>
                <rect x="20" y="16" width="70" height="40" rx="6" />
                <rect x="130" y="16" width="70" height="40" rx="6" class="stroke-highlight" />
                <rect x="75" y="76" width="70" height="32" rx="6" />
                <path d="M90 36h40M55 56l35 20M165 56l-35 20" />
              </template>
            </svg>
          </RouterLink>
          <div v-else class="grid h-[150px] place-items-center rounded-xl bg-warn-soft shadow-[inset_0_0_0_1px_var(--line)]">
            <TriangleAlert class="size-10 text-warn" :stroke-width="1.6" aria-hidden="true" />
          </div>

          <div class="flex min-w-0 items-center gap-2">
            <span class="min-w-0 truncate font-display text-base leading-none font-semibold" :title="chart.name">{{ chart.name }}</span>
            <Badge v-if="chart.status === 'unreadable'" variant="warn">{{ t("charts.unreadable") }}</Badge>
            <span class="ml-auto flex shrink-0 gap-0.5">
              <Button
                variant="ghost"
                size="icon"
                class="max-md:size-11"
                :aria-label="t('charts.rename', { name: chart.name })"
                :title="t('charts.rename', { name: chart.name })"
                @click="ask(chart, 'rename')"
              >
                <Pencil />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                class="hover:text-bad max-md:size-11"
                :aria-label="t('charts.remove', { name: chart.name })"
                :title="t('charts.remove', { name: chart.name })"
                @click="ask(chart, 'remove')"
              >
                <Trash2 />
              </Button>
            </span>
          </div>
          <template v-if="chart.status === 'unreadable'">
            <span class="eq-mono text-xs wrap-anywhere text-mute">{{ chart.line === null ? chart.error : t("charts.errorAt", { error: chart.error, line: chart.line }) }}</span>
            <span class="text-xs text-faint">{{ t("charts.unreadableHint") }}</span>
          </template>
          <span v-else class="eq-mono text-xs text-faint">{{ formatBytes(chart.size) }}</span>
        </li>
      </ul>

      <p class="m-0 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute">{{ t("charts.note") }}</p>
    </TabSection>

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
        <p :id="`${id}-renamed-hint`" class="text-xs" :class="renameError ? 'text-bad' : 'text-mute'">{{ renameError || t("charts.invalidName") }}</p>
      </div>
      <p v-if="changed" class="flex items-center gap-2 text-sm text-bad" role="alert"><TriangleAlert class="size-4 shrink-0" aria-hidden="true" />{{ t("charts.changed") }}</p>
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
      <p v-if="changed" class="flex items-center gap-2 text-sm text-bad" role="alert"><TriangleAlert class="size-4 shrink-0" aria-hidden="true" />{{ t("charts.changed") }}</p>
    </ConfirmDialog>
  </div>
</template>

