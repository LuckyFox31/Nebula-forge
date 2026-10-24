<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ArrowDown, ArrowUp, Trash2 } from "@lucide/vue";
import { DOCKER_DISK } from "../../../shared/activity";
import { inUse, type Volume } from "../../../shared/docker";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { formatBytes } from "@/lib/format";
import { BAR_CELLS, TONE_FILL, barCells, groupOf, type MapTone, type VolumeMap } from "@/lib/volume-map";
import { useActionsStore } from "@/stores/actions";

// The volumes in a table sorted by a column (Equinox, "Every volume"): the name in mono with its first
// container, the Proto, the size with a bar of squares in the colour of its Proto on the map, the status
// chip, the containers, and the button that deletes it once its name is typed again. While a running
// container uses it, the CLI refuses: the button is off and says to stop the Proto first.
// On a phone only the name, the size and the button stay (the status goes under the name); the
// containers come back from a wide screen. The shell has no TooltipProvider since #198: the hint of a
// locked button brings its own.
const props = defineProps<{
  volumes: Volume[];
  hideProto?: boolean;
  /** The map of the page, for the colour of each bar; the Proto colour of the sky otherwise. */
  map?: VolumeMap;
}>();
const emit = defineEmits<{ changed: [] }>();
const { t } = useI18n();
const actions = useActionsStore();

type Column = "name" | "proto" | "size" | "status";
const sort = ref<{ column: Column; descending: boolean }>({ column: "size", descending: true });
const statusRank = (volume: Volume) => (volume.status === "orphan" ? 0 : inUse(volume) ? 2 : 1);
const sorted = computed(() => {
  const { column, descending } = sort.value;
  const value = (volume: Volume): string | number =>
    column === "size" ? (volume.size ?? -1) : column === "status" ? statusRank(volume) : column === "proto" ? (volume.proto ?? "") : volume.name;
  return [...props.volumes].sort((a, b) => {
    const [x, y] = [value(a), value(b)];
    const order = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
    return descending ? -order : order;
  });
});

function sortBy(column: Column) {
  sort.value = { column, descending: sort.value.column === column ? !sort.value.descending : column === "size" };
}
const ariaSort = (column: Column) => (sort.value.column !== column ? "none" : sort.value.descending ? "descending" : "ascending");

function statusLabel(volume: Volume): string {
  if (volume.status === "orphan") return t("volumes.orphan");
  return inUse(volume) ? t("volumes.inUse") : t("volumes.used");
}
function statusVariant(volume: Volume): "destructive" | "ok" | "outline" {
  if (volume.status === "orphan") return "destructive";
  return inUse(volume) ? "ok" : "outline";
}
/** What is under the name: the first container that has it, or that none has. */
const subline = (volume: Volume) => volume.containers[0]?.name ?? t("volumes.noContainer");

// The bar beside the size: the largest volume shown fills it.
const largest = computed(() => Math.max(0, ...props.volumes.map((volume) => volume.size ?? 0)));
const cells = Array.from({ length: BAR_CELLS }, (_, index) => index);
function toneOf(volume: Volume): MapTone {
  if (volume.status === "orphan") return "bad";
  return (props.map && groupOf(props.map, volume)?.tone) || "sky-3";
}

const deleting = ref<Volume | null>(null);
const open = computed({ get: () => deleting.value !== null, set: (value) => !value && (deleting.value = null) });
async function remove() {
  const volume = deleting.value;
  if (!volume) return;
  if (await actions.runOnDisk("volume-delete", [volume.name], { confirm: volume.name })) {
    deleting.value = null;
    emit("changed");
  }
}
/** The sortable columns, with the screens they show on. */
const columns = computed(() => [
  { key: "name" as const, label: t("volumes.name"), class: "" },
  ...(props.hideProto ? [] : [{ key: "proto" as const, label: t("volumes.proto"), class: "hidden md:table-cell" }]),
  { key: "size" as const, label: t("volumes.size"), class: "" },
  { key: "status" as const, label: t("volumes.status"), class: "hidden md:table-cell" },
]);
</script>

<template>
  <Table class="table-fixed md:table-auto">
    <TableHeader>
      <TableRow class="hover:bg-transparent">
        <TableHead
          v-for="column in columns"
          :key="column.key"
          :aria-sort="ariaSort(column.key)"
          :class="[column.class, column.key === 'size' ? 'w-28 md:w-auto' : '', 'px-0 pr-4 align-middle']"
        >
          <button
            type="button"
            class="inline-flex min-h-11 items-center gap-1.5 rounded-sm uppercase hover:text-ink focus-visible:outline-2 focus-visible:outline-highlight md:min-h-8"
            :class="sort.column === column.key ? 'text-ink' : ''"
            :aria-label="t('volumes.sortBy', { column: column.label })"
            @click="sortBy(column.key)"
          >
            {{ column.label }}
            <ArrowDown v-if="sort.column === column.key && sort.descending" class="size-3.5" aria-hidden="true" />
            <ArrowUp v-else-if="sort.column === column.key" class="size-3.5" aria-hidden="true" />
          </button>
        </TableHead>
        <TableHead class="hidden px-0 pr-4 align-middle xl:table-cell">{{ t("volumes.containers") }}</TableHead>
        <TableHead class="w-12 px-0"><span class="sr-only">{{ t("common.actions") }}</span></TableHead>
      </TableRow>
    </TableHeader>
    <TableBody>
      <TableRow v-for="volume in sorted" :key="volume.name" class="h-16">
        <TableCell class="max-w-0 px-0 py-2 pr-4 md:max-w-72">
          <div class="flex min-w-0 flex-col gap-1">
            <span class="eq-mono truncate text-sm" :class="volume.status === 'orphan' ? 'text-bad' : 'text-ink'" :title="volume.name">{{ volume.name }}</span>
            <span class="flex min-w-0 items-center gap-2 text-xs text-faint">
              <span class="truncate">{{ subline(volume) }}</span>
              <Badge :variant="statusVariant(volume)" class="h-5 px-1.5 text-[10px] md:hidden">{{ statusLabel(volume) }}</Badge>
            </span>
          </div>
        </TableCell>
        <TableCell v-if="!hideProto" class="hidden px-0 py-2 pr-4 text-sm md:table-cell">
          <RouterLink
            v-if="volume.proto && volume.status === 'used'"
            :to="{ name: 'proto-volumes', params: { name: volume.proto } }"
            class="text-link hover:underline"
          >{{ volume.proto }}</RouterLink>
          <span v-else class="text-faint">{{ volume.proto ? t("volumes.deleted", { proto: volume.proto }) : t("common.none") }}</span>
        </TableCell>
        <TableCell class="px-0 py-2 pr-4">
          <div class="flex flex-col gap-1.5">
            <span class="eq-mono tabular-nums">{{ volume.size === null ? t("common.unknownSize") : formatBytes(volume.size) }}</span>
            <span class="hidden gap-0.5 md:flex" aria-hidden="true">
              <span
                v-for="cell in cells"
                :key="cell"
                class="size-[7px]"
                :class="cell < barCells(volume.size, largest) ? TONE_FILL[toneOf(volume)] : 'bg-sky-empty'"
              />
            </span>
          </div>
        </TableCell>
        <TableCell class="hidden px-0 py-2 pr-4 md:table-cell">
          <Badge :variant="statusVariant(volume)">{{ statusLabel(volume) }}</Badge>
        </TableCell>
        <TableCell class="hidden max-w-80 truncate px-0 py-2 pr-4 text-[13px] text-mute xl:table-cell">
          {{ volume.containers.map((container) => `${container.name} (${container.state})`).join(", ") || "—" }}
        </TableCell>
        <TableCell class="px-0 py-2 text-right">
          <TooltipProvider v-if="inUse(volume)">
          <Tooltip>
            <TooltipTrigger as-child>
              <span tabindex="0" class="inline-flex rounded-md focus-visible:outline-2 focus-visible:outline-highlight">
                <Button variant="ghost" size="icon" class="size-11 md:size-9" disabled :aria-label="t('volumes.runningHint', { proto: volume.proto ?? '' })"><Trash2 /></Button>
              </span>
            </TooltipTrigger>
            <TooltipContent>{{ t("volumes.runningHint", { proto: volume.proto ?? "" }) }}</TooltipContent>
          </Tooltip>
          </TooltipProvider>
          <Button
            v-else
            variant="ghost"
            size="icon"
            class="size-11 hover:text-bad md:size-9"
            :disabled="actions.running(DOCKER_DISK)"
            :aria-label="t('volumes.deleteTitle', { name: volume.name })"
            @click="deleting = volume"
          >
            <Trash2 />
          </Button>
        </TableCell>
      </TableRow>
    </TableBody>
  </Table>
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
</template>
