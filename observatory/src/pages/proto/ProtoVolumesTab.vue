<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { Trash2 } from "@lucide/vue";
import { DOCKER_DISK } from "../../../shared/activity";
import { inUse, type Volume } from "../../../shared/docker";
import type { Proto } from "../../../shared/protos";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { VOLUME_BAR_CELLS, volumeBars, volumeUse } from "@/lib/proto-data-tabs";
import { useActionsStore } from "@/stores/actions";
import { useProtoCountsStore } from "@/stores/proto-counts";

// The volumes of a Proto (spec #195, mockup Proto-volumes): those of its compose project, read through the route of all
// the volumes, largest first. Each row tells its name, who has it (its containers and their state), its size with a bar
// of ten squares (its largest volume fills it) and Delete, once its name is typed again. While a running container has
// it, the CLI refuses: the button is off, and the note under the list says to stop the Proto first.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const id = useId();
const counts = useProtoCountsStore();
const actions = useActionsStore();
const volumes = ref<Volume[] | null>(null);
const error = ref("");
const mine = computed(() =>
  volumes.value === null
    ? null
    : volumes.value.filter((volume) => volume.proto === props.proto.name).sort((a, b) => (b.size ?? -1) - (a.size ?? -1)),
);
const total = computed(() => {
  const sizes = mine.value?.map((volume) => volume.size).filter((size): size is number => size !== null) ?? [];
  return sizes.length > 0 ? formatBytes(sizes.reduce((sum, size) => sum + size, 0)) : null;
});
const bars = computed(() => volumeBars(mine.value ?? []));
const cells = Array.from({ length: VOLUME_BAR_CELLS }, (_, index) => index);

async function load() {
  try {
    volumes.value = (await api<{ volumes: Volume[] }>("/volumes")).volumes;
    // The count beside the tab follows the list.
    counts.noteVolumes(volumes.value);
    error.value = "";
  } catch (caught) {
    error.value = errorMessage(caught);
  }
}

/** The line under the name of a volume: its containers and their state, or that none has it. */
function useLine(volume: Volume): string {
  const use = volumeUse(volume);
  if (use.containers.length === 0) return t("volumes.tabNone");
  const state = use.state ? t(`proto.serviceStates.${use.state}`, use.state) : "";
  return t("volumes.usedBy", { containers: use.containers.join(", "), state });
}

const deleting = ref<Volume | null>(null);
const open = computed({ get: () => deleting.value !== null, set: (value) => !value && (deleting.value = null) });
async function remove() {
  const volume = deleting.value;
  if (!volume) return;
  if (await actions.runOnDisk("volume-delete", [volume.name], { confirm: volume.name })) {
    deleting.value = null;
    await load();
  }
}

onMounted(load);
watch(() => props.proto.name, load);
</script>

<template>
  <div>
    <!-- One root: the tab is the child of a page transition. -->
    <TabSection :id="`${id}-volumes`" :title="t('volumes.title')" :count="total">
      <template #meta><span class="max-md:hidden">{{ t("volumes.tabMeta") }}</span></template>
      <p v-if="error" class="m-0 text-sm text-bad" role="alert">{{ error }}</p>
      <div v-else-if="mine === null" class="grid gap-2"><Skeleton v-for="index in 2" :key="index" class="h-13 w-full" /></div>
      <p v-else-if="mine.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">{{ t("volumes.empty") }}</p>
      <ul v-else class="m-0 list-none border-b border-line p-0">
        <li v-for="volume in mine" :key="volume.name" class="flex min-h-13 flex-wrap items-center gap-x-3.5 gap-y-2 border-t border-line py-3">
          <span class="flex min-w-0 flex-[1_1_220px] flex-col gap-1.5">
            <span class="flex min-w-0 flex-wrap items-center gap-2">
              <span class="eq-mono text-[15px] break-all" :class="volume.status === 'orphan' ? 'text-bad' : 'text-ink'">{{ volume.name }}</span>
              <Badge v-if="volume.status === 'orphan'" variant="destructive">{{ t("volumes.orphan") }}</Badge>
            </span>
            <span class="text-[13px] text-mute">{{ useLine(volume) }}</span>
          </span>
          <span class="flex gap-[3px]" aria-hidden="true">
            <span
              v-for="cell in cells"
              :key="cell"
              class="size-2.5"
              :class="cell < (bars[volume.name] ?? 0) ? (volume.status === 'orphan' ? 'bg-bad' : 'bg-sky-3') : 'bg-sky-empty'"
            />
          </span>
          <span class="eq-mono w-[76px] text-right tabular-nums">{{ volume.size === null ? t("common.unknownSize") : formatBytes(volume.size) }}</span>
          <Button
            variant="outline"
            size="sm"
            class="max-md:h-11"
            :disabled="inUse(volume) || actions.running(DOCKER_DISK)"
            :title="inUse(volume) ? t('volumes.runningHint', { proto: proto.name }) : undefined"
            :aria-label="t('volumes.deleteTitle', { name: volume.name })"
            :aria-describedby="inUse(volume) ? `${id}-note` : undefined"
            @click="deleting = volume"
          >
            {{ t("common.delete") }}
          </Button>
        </li>
      </ul>
      <p v-if="mine && mine.length > 0" :id="`${id}-note`" class="m-0 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute">
        {{ t("volumes.tabNote", { proto: proto.name }) }}
      </p>
    </TabSection>

    <ConfirmDialog
      v-if="deleting"
      v-model:open="open"
      destructive
      :title="t('volumes.deleteTitle', { name: deleting.name })"
      :description="`${t('volumes.deleteDescription')}${deleting.containers.length ? ` ${t('volumes.deleteContainers')}` : ''}`"
      :confirm="t('common.delete')"
      :typed="deleting.name"
      :busy="actions.running(DOCKER_DISK)"
      @confirm="remove"
    >
      <template #icon><Trash2 /></template>
    </ConfirmDialog>
  </div>
</template>
