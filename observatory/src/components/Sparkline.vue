<script setup lang="ts">
import { computed } from "vue";

// A mini chart of a series, without axes: the shape of what a Proto used over the range.
const props = defineProps<{ values: number[]; color: string; max?: number }>();
const WIDTH = 80;
const HEIGHT = 24;
const path = computed(() => {
  if (props.values.length < 2) return "";
  const top = Math.max(props.max ?? 0, ...props.values) || 1;
  return props.values
    .map((value, index) => {
      const x = (index / (props.values.length - 1)) * WIDTH;
      const y = HEIGHT - 2 - (value / top) * (HEIGHT - 4);
      return `${index === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
});
</script>

<template>
  <svg :viewBox="`0 0 ${WIDTH} ${HEIGHT}`" class="h-6 w-20" preserveAspectRatio="none" aria-hidden="true">
    <path v-if="path" :d="`${path} L${WIDTH},${HEIGHT} L0,${HEIGHT} Z`" :style="{ fill: color, opacity: 0.15 }" />
    <path v-if="path" :d="path" fill="none" :style="{ stroke: color }" stroke-width="1.5" vector-effect="non-scaling-stroke" />
  </svg>
</template>
