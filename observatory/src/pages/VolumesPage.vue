<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RefreshCw, Search, Trash2 } from "@lucide/vue";
import { DOCKER_DISK } from "../../shared/activity";
import type { Volume } from "../../shared/docker";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import FadeScroll from "@/components/FadeScroll.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import VolumesTable from "@/components/volumes/VolumesTable.vue";
import { api, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";

// The volumes of Docker in a table sorted by a column: delete one from its row, or purge the orphans
// once their list is shown.
const { t } = useI18n();
const actions = useActionsStore();
const volumes = ref<Volume[] | null>(null);
const loading = ref(false);
const error = ref("");
const purging = ref(false);
const filter = ref("");
// The volumes whose name or Proto holds the filter.
const shownVolumes = computed(() => {
  const needle = filter.value.trim().toLowerCase();
  return (volumes.value ?? []).filter((volume) => !needle || `${volume.name} ${volume.proto ?? ""}`.toLowerCase().includes(needle));
});
const busy = computed(() => actions.running(DOCKER_DISK));
const orphans = computed(() => volumes.value?.filter((volume) => volume.status === "orphan") ?? []);
// The orphans shown when the purge was asked: only they go, whatever changed since.
const shown = ref<Volume[]>([]);
const total = (list: Volume[]) => formatBytes(list.reduce((sum, volume) => sum + (volume.size ?? 0), 0));

async function load() {
  loading.value = true;
  error.value = "";
  try {
    volumes.value = (await api<{ volumes: Volume[] }>("/volumes")).volumes;
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

function askPurge() {
  shown.value = orphans.value;
  purging.value = true;
}

async function purge() {
  const names = shown.value.map((volume) => volume.name);
  if (await actions.runOnDisk("volume-prune", names, { volumes: names })) purging.value = false;
  await load();
}

onMounted(load);
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div class="grid gap-0.5">
        <h1 class="text-2xl font-semibold tracking-tight">{{ t("volumes.title") }}</h1>
        <p class="text-sm text-muted-foreground">{{ t("volumes.description") }}</p>
      </div>
      <div class="flex w-full items-center gap-2 sm:w-auto">
        <div class="relative min-w-0 flex-1 sm:flex-none">
          <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input v-model="filter" type="search" :aria-label="t('volumes.filter')" :placeholder="t('volumes.filter')" class="w-full pl-8 sm:w-56" />
        </div>
        <Button variant="outline" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" />
          {{ t("common.refresh") }}
        </Button>
      </div>
    </div>
    <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>

    <Card v-if="volumes === null && !error" class="gap-3 p-4 card-elevated">
      <Skeleton v-for="index in 6" :key="index" class="h-9 w-full" />
    </Card>
    <Card v-else-if="volumes?.length === 0" class="items-center gap-3 py-12 text-center card-elevated">
      <component :is="ICONS.volume" class="size-10 text-muted-foreground" aria-hidden="true" />
      <p class="max-w-md text-sm text-muted-foreground">{{ t("volumes.empty") }}</p>
    </Card>
    <template v-else-if="volumes">
      <Card v-if="orphans.length" class="flex-row flex-wrap items-center justify-between gap-3 border-warning/40 bg-warning/5 px-5 py-4">
        <div class="grid gap-0.5">
          <p class="font-medium">{{ t("volumes.orphanSummary", { n: orphans.length, size: total(orphans) }, orphans.length) }}</p>
          <p class="text-sm text-muted-foreground">{{ t("volumes.orphanDescription") }}</p>
        </div>
        <Button variant="destructive" size="sm" :disabled="busy" @click="askPurge">
          <Trash2 />
          {{ t("volumes.purge") }}
        </Button>
      </Card>
      <Card class="py-2 card-elevated">
        <CardContent class="px-2">
          <VolumesTable :volumes="shownVolumes" @changed="load" />
        </CardContent>
      </Card>
      <p class="text-right text-xs text-muted-foreground tabular-nums">{{ t("volumes.total", { n: volumes.length, size: total(volumes) }) }}</p>
    </template>

    <ConfirmDialog
      v-model:open="purging"
      destructive
      :title="t('volumes.purgeTitle')"
      :description="t('volumes.purgeDescription')"
      :confirm="t('volumes.purgeConfirm', { n: shown.length }, shown.length)"
      :busy="busy"
      @confirm="purge"
    >
      <template #icon><Trash2 /></template>
      <FadeScroll class="max-h-48">
      <ul class="grid list-disc gap-1 pl-5 text-sm">
        <li v-for="volume in shown" :key="volume.name" class="break-all">
          {{ volume.name }}<span class="text-muted-foreground"> · {{ volume.size === null ? t("common.unknownSize") : formatBytes(volume.size) }}</span>
        </li>
      </ul>
      </FadeScroll>
    </ConfirmDialog>
  </div>
</template>
