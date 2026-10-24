<script setup lang="ts">
import { litDots, type Bar, type BarTone } from "@/lib/sky-bars";

// The matrix of dots of the sky (spec #195): a column per period (48 for 24 hours every 30 minutes),
// each a stack of dots lit from the bottom up to the average of the period, in the colour of its
// maximum, as lib/sky-bars.ts reads them; the column under way (the last) lit in ink, the dots of a
// period without data hatched. Under it, the times the caller gives, the last one "Now".
//
// It is an image whose description is the label (translated by the caller: the metric, its range and
// what the dots say). The times under it are for the eyes only.
const props = withDefaults(
  defineProps<{
    bars: Bar[];
    label: string;
    /** The dots of a column. */
    rows?: number;
    /** The times written under the matrix, evenly spread, the last at its right edge. */
    ticks?: string[];
  }>(),
  { rows: 12, ticks: () => [] },
);

/** The class of each colour. */
const FILL: Record<BarTone, string> = {
  "sky-1": "bg-sky-1",
  "sky-2": "bg-sky-2",
  "sky-3": "bg-sky-3",
  "sky-4": "bg-sky-4",
  warn: "bg-warn",
  bad: "bg-bad",
  empty: "bg-sky-empty",
};

/** The class of the dot of a column, counted from the bottom (0). */
function dot(bar: Bar, fromBottom: number, last: boolean): string {
  if (bar.tone === null) return "sky-hatch";
  if (fromBottom >= litDots(bar.height, props.rows)) return "bg-sky-empty";
  return last ? "bg-ink" : FILL[bar.tone];
}
</script>

<template>
  <div class="flex flex-col gap-3">
    <div class="flex items-end gap-0.5 md:gap-1" role="img" :aria-label="props.label">
      <div v-for="(bar, index) in props.bars" :key="bar.at" class="flex min-w-0 flex-1 flex-col items-center gap-0.5 md:gap-[3px]">
        <span
          v-for="row in props.rows"
          :key="row"
          class="aspect-square w-full max-w-[9px]"
          :class="dot(bar, props.rows - row, index === props.bars.length - 1)"
        />
      </div>
    </div>
    <div v-if="props.ticks.length" class="flex justify-between font-mono text-[11px] leading-none font-medium text-faint uppercase" aria-hidden="true">
      <span v-for="(tick, index) in props.ticks" :key="index">{{ tick }}</span>
    </div>
  </div>
</template>
