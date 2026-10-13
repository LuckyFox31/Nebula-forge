<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRouter } from "vue-router";
import { Info, LoaderCircle, Plus, RefreshCw, TriangleAlert } from "@lucide/vue";
import { CHART_NAME, type ChartList, chartsPath } from "../../../shared/charts";
import type { Proto } from "../../../shared/protos";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { ICONS } from "@/lib/icons";

// The Charts of a Proto (ADR 0034): drawings of Excalidraw in .nebula/charts of its folder, versioned with its code,
// that Nebula never commits. Each opens full screen; an unreadable one (invalid JSON, conflict markers of git) is told
// with its error, and never opened. A new one is created empty, under a name that follows the rules of a Proto.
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
            <Button v-if="chart.status === 'readable'" as-child variant="outline" size="sm">
              <RouterLink :to="{ name: 'chart', params: { name, chart: chart.name } }" :aria-label="t('charts.open', { name: chart.name })">
                <component :is="ICONS.charts" />{{ t("charts.openShort") }}
              </RouterLink>
            </Button>
          </li>
        </ul>
      </CardContent>
    </Card>
  </div>
</template>
