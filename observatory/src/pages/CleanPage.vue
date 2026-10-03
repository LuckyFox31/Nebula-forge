<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { Boxes, Container, Layers, RefreshCw, Sparkles } from "@lucide/vue";
import { DOCKER_DISK } from "../../shared/activity";
import type { CleanEstimate } from "../../shared/docker";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { formatBytes, formatPercent } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";

// Frees the disk of Docker in full knowledge: the space a clean would free, by category, then the
// clean after a confirmation; it never touches a volume.
const { t } = useI18n();
const actions = useActionsStore();
const estimate = ref<CleanEstimate | null>(null);
const loading = ref(false);
const error = ref("");
const confirming = ref(false);
const busy = computed(() => actions.running(DOCKER_DISK));

const categories = computed(() => {
  const value = estimate.value;
  if (!value) return [];
  return [
    { key: "images", label: t("clean.images"), icon: Layers, kind: value.images, count: t("clean.imagesCount", { n: value.images.count }, value.images.count), color: "var(--chart-1)" },
    { key: "containers", label: t("clean.containers"), icon: Container, kind: value.containers, count: t("clean.containersCount", { n: value.containers.count }, value.containers.count), color: "var(--chart-2)" },
    { key: "cache", label: t("clean.buildCache"), icon: Boxes, kind: value.build_cache, count: t("clean.entriesCount", { n: value.build_cache.count }, value.build_cache.count), color: "var(--chart-3)" },
  ].map((category) => ({ ...category, share: value.total > 0 ? category.kind.bytes / value.total : 0 }));
});

async function load() {
  loading.value = true;
  error.value = "";
  try {
    estimate.value = (await api<{ estimate: CleanEstimate }>("/docker/clean")).estimate;
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

async function clean() {
  if (await actions.runOnDisk("docker-clean")) confirming.value = false;
  // What is left to free: nothing, or what a stopped container still held.
  await load();
}

onMounted(load);
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div class="grid max-w-3xl gap-0.5">
        <h1 class="text-2xl font-semibold tracking-tight">{{ t("clean.title") }}</h1>
        <p class="text-sm text-muted-foreground">{{ t("clean.description") }}</p>
      </div>
      <Button variant="outline" size="sm" :disabled="loading" @click="load">
        <RefreshCw :class="{ 'animate-spin': loading }" />
        {{ t("common.refresh") }}
      </Button>
    </div>
    <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>

    <div v-if="estimate === null && !error" class="grid gap-4 lg:grid-cols-4">
      <Skeleton class="h-40 lg:col-span-4" />
      <Skeleton v-for="index in 3" :key="index" class="h-32" />
    </div>
    <template v-else-if="estimate">
      <Card class="gap-4 card-elevated">
        <CardHeader class="flex flex-wrap items-start justify-between gap-4">
          <div class="grid gap-1">
            <CardTitle class="flex items-center gap-2 text-3xl font-semibold tracking-tight tabular-nums">
              <component :is="ICONS.clean" class="size-6 text-primary" aria-hidden="true" />
              {{ t("clean.toFree", { size: formatBytes(estimate.total) }) }}
            </CardTitle>
            <CardDescription>{{ t("clean.toFreeHint") }}</CardDescription>
          </div>
          <Button :disabled="busy || loading || estimate.total === 0" @click="confirming = true">
            <component :is="ICONS.clean" />
            {{ t("clean.action", { size: formatBytes(estimate.total) }) }}
          </Button>
        </CardHeader>
        <CardContent class="grid gap-2">
          <div v-if="estimate.total > 0" class="flex h-3 overflow-hidden rounded-full bg-muted" aria-hidden="true">
            <div v-for="category in categories" :key="category.key" class="h-full transition-[width] duration-700" :style="{ width: `${category.share * 100}%`, background: category.color }" />
          </div>
          <p v-else class="flex items-center gap-2 text-sm text-success">
            <Sparkles class="size-4" aria-hidden="true" />
            {{ t("clean.nothing") }}
          </p>
        </CardContent>
      </Card>

      <div class="grid gap-4 md:grid-cols-3">
        <Card v-for="category in categories" :key="category.key" class="gap-2 px-5 py-4 card-elevated">
          <div class="flex items-center justify-between text-sm text-muted-foreground">
            <span class="flex items-center gap-2">
              <span class="size-2.5 rounded-sm" :style="{ background: category.color }" aria-hidden="true" />
              {{ category.label }}
            </span>
            <component :is="category.icon" class="size-4 opacity-70" aria-hidden="true" />
          </div>
          <p class="text-2xl font-semibold tracking-tight tabular-nums">{{ formatBytes(category.kind.bytes) }}</p>
          <p class="text-xs text-muted-foreground tabular-nums">
            {{ category.count }} · {{ t("clean.share", { share: formatPercent(category.share) }) }}
          </p>
        </Card>
      </div>
    </template>

    <ConfirmDialog
      v-if="estimate"
      v-model:open="confirming"
      :title="t('clean.confirmTitle')"
      :description="t('clean.confirmDescription')"
      :confirm="t('clean.action', { size: formatBytes(estimate.total) })"
      :busy="busy"
      @confirm="clean"
    />
  </div>
</template>
