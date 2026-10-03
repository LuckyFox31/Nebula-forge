<script setup lang="ts">
import { HISTORY_RANGES, type HistoryRange } from "../../shared/metrics";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";

const range = defineModel<HistoryRange>({ required: true });
defineProps<{ label: string }>();
const ranges = Object.keys(HISTORY_RANGES) as HistoryRange[];
</script>

<template>
  <ToggleGroup
    type="single"
    variant="outline"
    size="sm"
    :model-value="range"
    :aria-label="label"
    @update:model-value="(value) => value && (range = value as HistoryRange)"
  >
    <ToggleGroupItem v-for="candidate in ranges" :key="candidate" :value="candidate" class="px-3 tabular-nums">
      {{ candidate }}
    </ToggleGroupItem>
  </ToggleGroup>
</template>
