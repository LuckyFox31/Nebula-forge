<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { formatBytes } from "@/lib/format";
import { TONE_FILL, type MapGroup, type VolumeMap } from "@/lib/volume-map";

// The map of the space of the volumes (Equinox): a hundred squares, 50 across on a computer and 25 on
// a phone, each about the same share of the space, coloured by the Proto that holds it (the orphans in
// the colour of danger), then its legend. The squares are one image for readers, described by the
// legend in words; a volume whose size Docker cannot tell holds no square, and its group says so.
const props = defineProps<{ map: VolumeMap }>();
const { t } = useI18n();

/** The name of a group in the legend. */
function nameOf(group: MapGroup): string {
  if (group.kind === "orphans") return t("volumes.orphansGroup");
  if (group.kind === "others") return t("volumes.othersGroup");
  if (group.kind === "none") return t("volumes.noProtoGroup");
  return group.key;
}
/** The size of a group: its known bytes, and how many of its volumes have no known size. */
function sizeOf(group: MapGroup): string {
  const unknown = group.unknown ? t("volumes.unknownCount", { n: group.unknown }, group.unknown) : "";
  if (group.bytes === 0 && group.unknown) return unknown;
  return unknown ? `${formatBytes(group.bytes)} + ${unknown}` : formatBytes(group.bytes);
}

const fill = computed(() => new Map(props.map.groups.map((group) => [group.key, TONE_FILL[group.tone]])));
const description = computed(() =>
  props.map.total > 0
    ? props.map.groups.map((group) => t("volumes.mapEntry", { name: nameOf(group), size: sizeOf(group) })).join(", ")
    : t("volumes.mapEmpty"),
);
</script>

<template>
  <div class="flex flex-col gap-4">
    <div class="grid grid-cols-[repeat(25,minmax(0,1fr))] gap-[3px] md:grid-cols-[repeat(50,minmax(0,1fr))]" role="img" :aria-label="description">
      <span
        v-for="(cell, index) in map.cells"
        :key="index"
        class="aspect-square"
        :class="cell === null ? 'bg-sky-empty' : fill.get(cell)"
      />
    </div>
    <p v-if="map.total === 0" class="text-sm text-mute" aria-hidden="true">{{ t("volumes.mapEmpty") }}</p>
    <ul class="flex flex-wrap gap-x-7 gap-y-2.5" role="list" aria-hidden="true">
      <li v-for="group in map.groups" :key="group.key" class="inline-flex items-center gap-2.5">
        <span class="size-3 shrink-0" :class="TONE_FILL[group.tone]" />
        <span class="text-sm">{{ nameOf(group) }}</span>
        <span class="eq-mono text-faint">{{ sizeOf(group) }}</span>
      </li>
    </ul>
  </div>
</template>
