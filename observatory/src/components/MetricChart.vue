<script setup lang="ts" generic="Point extends { at: number }">
import { computed } from "vue";
import { VisArea, VisAxis, VisLine, VisXYContainer } from "@unovis/vue";
import { type ChartConfig, ChartContainer, ChartCrosshair, ChartLegendContent, ChartTooltip } from "@/components/ui/chart";
import { cn } from "@/lib/utils";

interface ChartSeries {
  /** The field of the points it shows: a number. */
  key: keyof Point & string;
  label: string;
  color: string;
}

// A chart of the history: one line per series over time, filled when alone. The vertical axis
// starts at 0, and stops at max when given (100% of the CPU, the whole memory).
const props = defineProps<{
  points: Point[];
  series: ChartSeries[];
  format: (value: number) => string;
  tick: (at: number) => string;
  time: (at: number) => string;
  max?: number;
  /** Its height, h-44 by default. */
  class?: string;
}>();

const config = computed<ChartConfig>(() =>
  Object.fromEntries(props.series.map((series) => [series.key, { label: series.label, color: series.color }])),
);
const x = (point: Point) => point.at;
const value = (point: Point, key: string) => Number(point[key as keyof Point] ?? 0);
const y = computed(() => props.series.map((series) => (point: Point) => value(point, series.key)));
const colors = computed(() => props.series.map((series) => series.color));
// Four times spread over the range: left to itself, the axis may only mark its two ends, which a
// day apart read the same.
const ticks = computed(() => {
  const first = props.points[0]?.at;
  const last = props.points.at(-1)?.at;
  if (first === undefined || last === undefined || first === last) return undefined;
  return [0, 1, 2, 3].map((step) => first + ((last - first) * step) / 3);
});

// The labels and values are the Observatory's own: no text from outside goes into this HTML.
function tooltip(point: Point): string {
  const rows = props.series
    .map(
      (series) =>
        `<div class="flex items-center gap-2"><span class="size-2.5 shrink-0 rounded-xs" style="background:${series.color}"></span>` +
        `<span class="text-muted-foreground">${series.label}</span>` +
        `<span class="ml-auto pl-3 font-mono font-medium tabular-nums text-foreground">${props.format(value(point, series.key))}</span></div>`,
    )
    .join("");
  return (
    `<div class="grid min-w-[8rem] gap-1.5 rounded-lg border border-border/50 bg-background px-2.5 py-1.5 text-xs shadow-xl">` +
    `<div class="font-medium">${props.time(point.at)}</div>${rows}</div>`
  );
}
</script>

<template>
  <ChartContainer :config="config" :class="cn('aspect-auto h-44', props.class)" cursor>
    <VisXYContainer :data="points" :y-domain="[0, max]" :margin="{ left: 4, right: 8 }">
      <VisArea v-if="series.length === 1" :x="x" :y="y[0]" :color="colors[0]" :opacity="0.25" />
      <VisLine :x="x" :y="y" :color="colors" :line-width="1.5" />
      <VisAxis type="x" :x="x" :tick-format="tick" :tick-values="ticks" :grid-line="false" :domain-line="false" />
      <VisAxis type="y" :tick-format="format" :num-ticks="3" :domain-line="false" />
      <ChartTooltip />
      <ChartCrosshair :template="tooltip" :color="colors" />
    </VisXYContainer>
    <ChartLegendContent v-if="series.length > 1" />
  </ChartContainer>
</template>
