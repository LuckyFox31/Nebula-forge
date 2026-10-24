<script setup lang="ts">
import type { Bar, BarTone } from "@/lib/sky-bars";

// The bars of the sky (spec #195): one per period, side by side, from the bottom. The height is the
// average of the period (6 % at least, so that a quiet hour still shows), the colour its maximum, as
// lib/sky-bars.ts reads them; a period without data is hatched over the whole height, an empty one
// (no Pulse in that hour) a low empty bar. The caller gives the height of the whole (class="h-24").
//
// It is an image whose description is the label (translated by the caller: the metric, its range and
// what the bars say). Decorative, when the same is written beside it, or when it sits in a control
// whose name already says it (a tab of the band), it is hidden from readers.
const props = withDefaults(
  defineProps<{
    bars: Bar[];
    /** The accessible description. Required unless decorative. */
    label?: string;
    decorative?: boolean;
    /** The last bar, the period under way, drawn full and the others a little softer, as in the mockup. */
    stressLast?: boolean;
  }>(),
  { label: undefined, decorative: false, stressLast: false },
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

/** The lowest height of a bar with data, as a share: a bar of 0 % would vanish. */
const MIN_HEIGHT = 0.06;

function height(bar: Bar): string {
  if (bar.height === null) return "100%";
  return `${Math.round(Math.max(MIN_HEIGHT, bar.tone === "empty" ? 0 : bar.height) * 100)}%`;
}
</script>

<template>
  <span
    class="flex items-end gap-0.5"
    :role="props.decorative ? undefined : 'img'"
    :aria-label="props.decorative ? undefined : props.label"
    :aria-hidden="props.decorative ? 'true' : undefined"
  >
    <span
      v-for="(bar, index) in props.bars"
      :key="bar.at"
      class="min-w-0 flex-1"
      :class="[
        bar.tone === null ? 'sky-hatch' : FILL[bar.tone],
        props.stressLast && bar.tone !== null && index < props.bars.length - 1 ? 'opacity-[.88]' : '',
      ]"
      :style="{ height: height(bar) }"
      :data-tone="bar.tone ?? 'none'"
    />
  </span>
</template>
