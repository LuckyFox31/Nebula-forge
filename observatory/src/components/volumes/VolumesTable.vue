<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { motion } from "motion-v";
import { ArrowDown, ArrowUp, ArrowUpDown, Trash2 } from "@lucide/vue";
import { DOCKER_DISK } from "../../../shared/activity";
import { inUse, type Volume } from "../../../shared/docker";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatBytes } from "@/lib/format";
import { useActionsStore } from "@/stores/actions";

// The volumes in a table sorted by a column; one is deleted from its row once its name is typed
// again. While a running container uses it, the CLI refuses: the Proto must be stopped first.
const props = defineProps<{ volumes: Volume[]; hideProto?: boolean }>();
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
const columns = computed(() =>
  [
    { key: "name" as const, label: t("volumes.name") },
    ...(props.hideProto ? [] : [{ key: "proto" as const, label: t("volumes.proto") }]),
    { key: "size" as const, label: t("volumes.size") },
    { key: "status" as const, label: t("volumes.status") },
  ],
);
</script>

<template>
  <Table>
    <TableHeader>
      <TableRow>
        <TableHead v-for="column in columns" :key="column.key" :aria-sort="ariaSort(column.key)" :class="column.key === 'size' ? 'text-right' : ''">
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded-sm hover:text-foreground"
            :aria-label="t('volumes.sortBy', { column: column.label })"
            @click="sortBy(column.key)"
          >
            {{ column.label }}
            <ArrowDown v-if="sort.column === column.key && sort.descending" class="size-3.5" aria-hidden="true" />
            <ArrowUp v-else-if="sort.column === column.key" class="size-3.5" aria-hidden="true" />
            <ArrowUpDown v-else class="size-3.5 opacity-40" aria-hidden="true" />
          </button>
        </TableHead>
        <TableHead>{{ t("volumes.containers") }}</TableHead>
        <TableHead class="w-12"><span class="sr-only">{{ t("common.actions") }}</span></TableHead>
      </TableRow>
    </TableHeader>
    <TableBody>
      <motion.tr
        v-for="(volume, index) in sorted"
        :key="volume.name"
        class="border-b transition-colors hover:bg-muted/50"
        :initial="{ opacity: 0, y: 4 }"
        :animate="{ opacity: 1, y: 0 }"
        :transition="{ delay: Math.min(index, 20) * 0.025, duration: 0.2 }"
      >
        <TableCell class="max-w-72 truncate font-medium" :title="volume.name">{{ volume.name }}</TableCell>
        <TableCell v-if="!hideProto">
          <RouterLink
            v-if="volume.proto && volume.status === 'used'"
            :to="{ name: 'proto-volumes', params: { name: volume.proto } }"
            class="text-primary hover:underline"
          >{{ volume.proto }}</RouterLink>
          <span v-else class="text-muted-foreground">{{ volume.proto ? t("volumes.deleted", { proto: volume.proto }) : t("common.none") }}</span>
        </TableCell>
        <TableCell class="text-right tabular-nums">{{ volume.size === null ? t("common.unknownSize") : formatBytes(volume.size) }}</TableCell>
        <TableCell><StateBadge :state="inUse(volume) ? 'running' : volume.status" :label="statusLabel(volume)" /></TableCell>
        <TableCell class="max-w-80 truncate text-sm text-muted-foreground">
          {{ volume.containers.map((container) => `${container.name} (${container.state})`).join(", ") || "—" }}
        </TableCell>
        <TableCell class="text-right">
          <Tooltip v-if="inUse(volume)">
            <TooltipTrigger as-child>
              <span tabindex="0" class="inline-flex">
                <Button variant="ghost" size="icon-sm" disabled :aria-label="t('volumes.runningHint', { proto: volume.proto ?? '' })"><Trash2 /></Button>
              </span>
            </TooltipTrigger>
            <TooltipContent>{{ t("volumes.runningHint", { proto: volume.proto ?? "" }) }}</TooltipContent>
          </Tooltip>
          <Button
            v-else
            variant="ghost"
            size="icon-sm"
            class="text-destructive hover:text-destructive"
            :disabled="actions.running(DOCKER_DISK)"
            :aria-label="t('volumes.deleteTitle', { name: volume.name })"
            @click="deleting = volume"
          >
            <Trash2 />
          </Button>
        </TableCell>
      </motion.tr>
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
