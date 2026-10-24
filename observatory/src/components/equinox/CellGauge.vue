<script setup lang="ts">
import { computed } from "vue";
import { GAUGE_CELLS, type GaugeThresholds, type GaugeTone, readGauge } from "@/lib/gauge";

// The ten-cell gauge of Equinox: ten squares of 10 px, 3 px apart, filled from the left in the third
// level of the sky, in warn from 90 % of the maximum, in bad at the maximum (lib/gauge.ts reads the
// value). The memory of a Proto, the disk of the server, a share of a total.
//
// It is an image whose description is the label (for example "1.5 of 4 GB", translated by the
// caller): readers hear the figures, not ten squares. Decorative, when the same figures are written
// beside it, it is hidden from them.
const props = defineProps<{
  value: number;
  max: number;
  /** The accessible description: the figures the gauge draws. Required unless decorative. */
  label?: string;
  /** Hidden from readers, the figures being written beside it. */
  decorative?: boolean;
  /** Where the tones change; 90 % and 100 % by default. */
  thresholds?: GaugeThresholds;
  /** A tone imposed whatever the value (a Proto killed by its ceiling, say). */
  tone?: GaugeTone;
}>();

const reading = computed(() => readGauge(props.value, props.max, props.thresholds));
const tone = computed(() => props.tone ?? reading.value.tone);

/** The colour of the filled cells, by tone. */
const FILL: Record<GaugeTone, string> = { normal: "bg-sky-3", warn: "bg-warn", bad: "bg-bad" };
</script>

<template>
  <span
    class="inline-flex shrink-0 gap-[3px]"
    :role="props.decorative ? undefined : 'img'"
    :aria-label="props.decorative ? undefined : props.label"
    :aria-hidden="props.decorative ? 'true' : undefined"
    :data-tone="tone"
  >
    <span
      v-for="cell in GAUGE_CELLS"
      :key="cell"
      class="size-2.5"
      :class="cell <= reading.filled ? FILL[tone] : 'bg-sky-empty'"
    />
  </span>
</template>
