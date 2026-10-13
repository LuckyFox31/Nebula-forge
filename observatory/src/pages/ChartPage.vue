<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { onBeforeRouteLeave, RouterLink, useRoute } from "vue-router";
import { ArrowLeft, CircleAlert, LoaderCircle, TriangleAlert } from "@lucide/vue";
import { type Chart, chartPath } from "../../shared/charts";
import type { EditorHandle, EditorSettings } from "@/components/charts-editor/excalidraw-island";
import { Button } from "@/components/ui/button";
import { ApiError, api, errorMessage } from "@/lib/api";
import { openSaver, READ_INTERVAL_MS, type SaverCommand, type SaverEvent, type SaverModel, type SaverState, stepSaver } from "@/lib/chart-saver";
import { useTheme } from "@/lib/theme";

// A Chart of a Proto, full screen (ADR 0034): the editor of Excalidraw, loaded with React only now, in a chunk of its
// own. The editor tells each change; the machine of lib/chart-saver.ts decides when to write it, through the API, only
// over the file read, and when to read the file again, to show what the Claude session draws meanwhile. Theme and
// language follow the Observatory.
const { t, locale } = useI18n();
const route = useRoute();
const proto = computed(() => String(route.params.name));
const chart = computed(() => String(route.params.chart));
const theme = useTheme();

const host = ref<HTMLElement | null>(null);
const editor = shallowRef<EditorHandle | null>(null);
const loading = ref(true);
const loadError = ref<string | null>(null);
const state = ref<SaverState>("clean");
const saveError = ref<string | null>(null);
let model: SaverModel | null = null;
let timer: ReturnType<typeof setTimeout> | undefined;
let poller: ReturnType<typeof setInterval> | undefined;

/** The languages of Excalidraw for those of the Observatory. */
const LANGUAGES: Record<string, string> = { en: "en", fr: "fr-FR", es: "es-ES", de: "de-DE" };
const settings = computed<EditorSettings>(() => ({
  theme: theme.state.value === "dark" ? "dark" : "light",
  langCode: LANGUAGES[locale.value] ?? "en",
}));

function dispatch(event: SaverEvent) {
  if (model === null) return;
  const step = stepSaver(model, event);
  model = step.model;
  for (const command of step.commands) run(command);
}

function run(command: SaverCommand) {
  switch (command.type) {
    case "schedule":
      clearTimeout(timer);
      timer = setTimeout(() => dispatch({ type: "delay-ended" }), command.ms);
      return;
    case "cancel":
      clearTimeout(timer);
      return;
    case "show":
      state.value = command.state;
      saveError.value = command.error;
      return;
    case "write":
      void write(command.content, command.expect);
      return;
    case "read":
      void read(command.id);
      return;
    case "load":
      editor.value?.load(command.content);
  }
}

async function read(id: number) {
  try {
    const { chart: current } = await api<{ chart: Chart }>(chartPath(proto.value, chart.value));
    dispatch({ type: "read", id, content: current.content, sha256: current.sha256 });
  } catch (caught) {
    dispatch({ type: "read-failed", id, message: errorMessage(caught) });
  }
}

/** Asks the machine to read the file again, unless the page is hidden: nobody would see what changed. */
function poll() {
  if (!document.hidden) dispatch({ type: "poll" });
}

async function write(content: string, expect: string) {
  try {
    const { sha256 } = await api<{ sha256: string }>(chartPath(proto.value, chart.value), { method: "POST", body: { content, expect } });
    dispatch({ type: "written", sha256 });
  } catch (caught) {
    const message = errorMessage(caught);
    dispatch(caught instanceof ApiError && caught.changed ? { type: "write-conflict", message } : { type: "write-failed", message });
  }
}

async function open() {
  try {
    const [{ chart: read }, island] = await Promise.all([
      api<{ chart: Chart }>(chartPath(proto.value, chart.value)),
      import("@/components/charts-editor/excalidraw-island"),
    ]);
    model = openSaver(read.content, read.sha256);
    loading.value = false;
    if (host.value === null) return;
    editor.value = island.mountEditor(host.value, {
      ...settings.value,
      content: read.content,
      onChange: (content) => dispatch({ type: "changed", content }),
    });
    poller = setInterval(poll, READ_INTERVAL_MS);
  } catch (caught) {
    loading.value = false;
    loadError.value = caught instanceof ApiError ? caught.message : errorMessage(caught);
  }
}

/** Asks before the page closes while a change is not written yet. */
function beforeUnload(event: BeforeUnloadEvent) {
  if (state.value === "clean") return;
  dispatch({ type: "flush" });
  event.preventDefault();
}

watch(settings, (next) => editor.value?.update(next));
onMounted(() => {
  window.addEventListener("beforeunload", beforeUnload);
  void open();
});
// Leaving the page writes at once what waits: the write ends on its own.
onBeforeRouteLeave(() => dispatch({ type: "flush" }));
onBeforeUnmount(() => {
  window.removeEventListener("beforeunload", beforeUnload);
  clearTimeout(timer);
  clearInterval(poller);
  editor.value?.unmount();
});
</script>

<template>
  <div class="fixed inset-0 flex flex-col bg-background">
    <header class="flex h-12 shrink-0 items-center gap-2 border-b px-2 sm:px-4">
      <Button as-child variant="ghost" size="sm">
        <RouterLink :to="{ name: 'proto-charts', params: { name: proto } }" :aria-label="t('charts.back', { proto })">
          <ArrowLeft />
          <span class="sr-only sm:not-sr-only">{{ proto }}</span>
        </RouterLink>
      </Button>
      <h1 class="min-w-0 truncate font-mono text-sm font-medium">{{ chart }}</h1>
      <p class="ml-auto flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground" role="status">
        <LoaderCircle v-if="state === 'saving'" class="size-3.5 animate-spin" aria-hidden="true" />
        <CircleAlert v-else-if="saveError" class="size-3.5 text-destructive" aria-hidden="true" />
        <span v-if="saveError" class="truncate text-destructive" :title="saveError">{{ t("charts.saveFailed", { error: saveError }) }}</span>
        <span v-else-if="!loading && !loadError">{{ t(`charts.states.${state}`) }}</span>
      </p>
    </header>
    <div
      v-if="state === 'conflict'"
      class="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-destructive/30 bg-destructive/10 px-3 py-2 text-sm sm:px-4"
      role="alert"
    >
      <TriangleAlert class="size-4 shrink-0 text-destructive" aria-hidden="true" />
      <p class="min-w-0 flex-1 basis-60">{{ t("charts.conflict.text") }}</p>
      <div class="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" @click="dispatch({ type: 'reload' })">{{ t("charts.conflict.reload") }}</Button>
        <Button size="sm" variant="destructive" @click="dispatch({ type: 'overwrite' })">{{ t("charts.conflict.overwrite") }}</Button>
      </div>
    </div>
    <div class="relative min-h-0 flex-1">
      <div v-if="loading" class="absolute inset-0 flex items-center justify-center gap-2 text-sm text-muted-foreground">
        <LoaderCircle class="size-4 animate-spin" aria-hidden="true" />{{ t("charts.loading") }}
      </div>
      <div v-else-if="loadError" class="mx-auto mt-10 grid max-w-xl gap-2 px-4 text-sm" role="alert">
        <p class="font-medium">{{ t("charts.loadFailed", { name: chart }) }}</p>
        <p class="break-words font-mono text-xs text-destructive">{{ loadError }}</p>
      </div>
      <div ref="host" class="nebula-chart-editor absolute inset-0" :class="{ invisible: loading || loadError }" />
    </div>
  </div>
</template>
