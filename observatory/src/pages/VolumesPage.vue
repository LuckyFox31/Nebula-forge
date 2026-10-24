<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RefreshCw, Search, Trash2 } from "@lucide/vue";
import { DOCKER_DISK } from "../../shared/activity";
import type { Volume } from "../../shared/docker";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import FadeScroll from "@/components/FadeScroll.vue";
import { MonoLabel, SectionHeader } from "@/components/equinox";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import VolumeSpaceMap from "@/components/volumes/VolumeSpaceMap.vue";
import VolumesTable from "@/components/volumes/VolumesTable.vue";
import { api, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { volumeMap } from "@/lib/volume-map";
import { useActionsStore } from "@/stores/actions";

// The page Volumes of Equinox: a head sentence (the space of every volume, and what the orphans take),
// the map of the space by Proto (lib/volume-map.ts) with the orphans put forward and their purge, then
// every volume in a table sorted by a column, one deleted from its row once its name is typed again.
// Everything rests on the routes of the volumes: nothing is computed on the server for the map.
const { t } = useI18n();
const actions = useActionsStore();
const volumes = ref<Volume[] | null>(null);
const loading = ref(false);
const error = ref("");
const purging = ref(false);
const filter = ref("");
// The volumes whose name or Proto holds the filter: the table only, the map and the head keep them all.
const shownVolumes = computed(() => {
  const needle = filter.value.trim().toLowerCase();
  return (volumes.value ?? []).filter((volume) => !needle || `${volume.name} ${volume.proto ?? ""}`.toLowerCase().includes(needle));
});
const busy = computed(() => actions.running(DOCKER_DISK));
const orphans = computed(() => volumes.value?.filter((volume) => volume.status === "orphan") ?? []);
const map = computed(() => volumeMap(volumes.value ?? []));
// The orphans shown when the purge was asked: only they go, whatever changed since.
const shown = ref<Volume[]>([]);
const bytes = (list: Volume[]) => list.reduce((sum, volume) => sum + (volume.size ?? 0), 0);
const total = (list: Volume[]) => formatBytes(bytes(list));
const sizeOf = (volume: Volume) => (volume.size === null ? t("common.unknownSize") : formatBytes(volume.size));

/** The head sentence: the space of every volume, then what the orphans take, in the colour of danger. */
const headline = computed(() => {
  const list = volumes.value ?? [];
  const params = { n: list.length, size: total(list) };
  return orphans.value.length ? t("volumes.headlineWithOrphans", params, list.length) : t("volumes.headline", params, list.length);
});
const orphanClause = computed(() => {
  const count = orphans.value.length;
  if (!count) return "";
  const size = bytes(orphans.value);
  return size > 0 ? t("volumes.orphaned", { size: formatBytes(size) }) : t("volumes.orphanCount", { n: count }, count);
});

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
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-6 pb-16 md:gap-9">
    <header class="flex flex-wrap items-end gap-5">
      <div class="flex max-w-[800px] flex-col gap-3">
        <MonoLabel>{{ t("volumes.eyebrow") }}</MonoLabel>
        <h1 class="m-0 font-display text-[38px] leading-none font-semibold tracking-[-0.035em] md:text-[56px]">
          <template v-if="volumes">
            {{ headline }}
            <span v-if="orphanClause" class="text-bad">{{ orphanClause }}</span>
          </template>
          <template v-else>{{ t("volumes.title") }}</template>
        </h1>
        <p class="m-0 text-[15px] leading-normal text-mute">{{ t("volumes.lead") }}</p>
      </div>
      <div class="flex w-full flex-wrap gap-2.5 md:ml-auto md:w-auto">
        <label class="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-lg px-3 text-mute shadow-[inset_0_0_0_1px_var(--line)] focus-within:outline-2 focus-within:outline-highlight md:min-w-56 md:flex-none">
          <Search class="size-4 shrink-0" aria-hidden="true" />
          <input
            v-model="filter"
            type="search"
            class="min-w-0 flex-1 border-0 bg-transparent text-sm text-ink outline-none placeholder:text-faint"
            :aria-label="t('volumes.filter')"
            :placeholder="t('volumes.filter')"
          />
        </label>
        <Button variant="outline" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" />
          {{ t("common.refresh") }}
        </Button>
      </div>
    </header>
    <p v-if="error" class="text-sm text-bad" role="alert">{{ error }}</p>

    <div v-if="volumes === null && !error" class="grid gap-3">
      <Skeleton class="h-24 w-full" />
      <Skeleton v-for="index in 5" :key="index" class="h-12 w-full" />
    </div>
    <div v-else-if="volumes?.length === 0" class="flex flex-col items-center gap-3 rounded-card bg-raise py-12 text-center shadow-[inset_0_0_0_1px_var(--line)]">
      <component :is="ICONS.volume" class="size-10 text-mute" aria-hidden="true" />
      <p class="max-w-md text-sm text-mute">{{ t("volumes.empty") }}</p>
    </div>
    <template v-else-if="volumes">
      <section class="flex flex-col gap-4" aria-labelledby="volumes-map">
        <SectionHeader :index="1" id="volumes-map" :title="t('volumes.mapTitle')">
          <template v-if="map.cellBytes > 0" #action>
            <MonoLabel class="hidden md:inline">{{ t("volumes.mapCell", { size: formatBytes(map.cellBytes) }) }}</MonoLabel>
          </template>
        </SectionHeader>
        <VolumeSpaceMap :map="map" />
        <div
          v-if="orphans.length"
          class="flex flex-wrap items-center gap-3.5 rounded-2xl bg-bad-soft px-[18px] py-4 shadow-[inset_0_0_0_1px_var(--bad)]"
        >
          <span class="flex flex-[1_1_320px] flex-col gap-1">
            <span class="font-display text-base leading-snug font-semibold">{{ t("volumes.orphanSummary", { n: orphans.length, size: total(orphans) }, orphans.length) }}</span>
            <span class="text-[13px] text-mute">{{ t("volumes.orphanDescription") }}</span>
          </span>
          <Button class="w-full bg-bad text-on-bad hover:bg-bad/90 sm:w-auto" :disabled="busy" @click="askPurge">
            <Trash2 />
            {{ t("volumes.purge") }}
          </Button>
        </div>
      </section>

      <section class="flex flex-col gap-3" aria-labelledby="volumes-every">
        <SectionHeader :index="2" id="volumes-every" :title="t('volumes.everyTitle')" />
        <VolumesTable :volumes="shownVolumes" :map="map" @changed="load" />
        <div class="flex flex-wrap justify-between gap-2 text-[13px] text-faint">
          <span>{{ t("volumes.footnote") }}</span>
          <span class="font-mono text-xs tabular-nums">{{ t("volumes.total", { n: volumes.length, size: total(volumes) }) }}</span>
        </div>
      </section>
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
      <FadeScroll class="max-h-48 rounded-lg bg-raise-2">
        <ul class="flex flex-col gap-1.5 p-3" role="list">
          <li v-for="volume in shown" :key="volume.name" class="eq-mono flex justify-between gap-3">
            <span class="min-w-0 break-all">{{ volume.name }}</span>
            <span class="shrink-0 text-faint">{{ sizeOf(volume) }}</span>
          </li>
        </ul>
      </FadeScroll>
    </ConfirmDialog>
  </div>
</template>
