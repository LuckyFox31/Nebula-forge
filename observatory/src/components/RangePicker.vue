<script setup lang="ts">
import { HISTORY_RANGES, type HistoryRange } from "../../shared/metrics";
import { Button } from "@/components/ui/button";

const range = defineModel<HistoryRange>({ required: true });
const ranges = Object.keys(HISTORY_RANGES) as HistoryRange[];
</script>

<template>
  <div class="flex gap-1" role="group" aria-label="History range">
    <Button
      v-for="candidate in ranges"
      :key="candidate"
      size="sm"
      :variant="candidate === range ? 'outline' : 'ghost'"
      :aria-pressed="candidate === range"
      @click="range = candidate"
    >
      {{ candidate }}
    </Button>
  </div>
</template>
