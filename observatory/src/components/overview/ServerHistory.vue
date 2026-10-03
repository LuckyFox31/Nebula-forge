<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import MetricChart from "@/components/MetricChart.vue";
import RangePicker from "@/components/RangePicker.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatBytes, formatPercent, formatTick, formatTime } from "@/lib/format";
import { useMetricsStore } from "@/stores/metrics";

// The charts of the server over the chosen range: four small ones in a grid.
const { t } = useI18n();
const metrics = useMetricsStore();
const points = computed(() => metrics.history?.server ?? []);
const memoryTotal = computed(() => Math.max(0, ...points.value.map((point) => point.memoryTotal)));
const diskTotal = computed(() => Math.max(0, ...points.value.map((point) => point.diskTotal)));
const tick = (at: number) => formatTick(at, metrics.range);
const time = (at: number) => formatTime(at, metrics.range);
const rate = (bytes: number) => `${formatBytes(bytes)}/s`;
const charts = computed(() => [
  { title: t("history.cpu"), series: [{ key: "cpu" as const, label: t("history.cpu"), color: "var(--chart-1)" }], format: formatPercent, max: 1 },
  { title: t("history.memory"), series: [{ key: "memoryUsed" as const, label: t("history.used"), color: "var(--chart-2)" }], format: formatBytes, max: memoryTotal.value || undefined },
  {
    title: t("history.network"),
    series: [
      { key: "networkReceived" as const, label: t("history.received"), color: "var(--chart-3)" },
      { key: "networkSent" as const, label: t("history.sent"), color: "var(--chart-4)" },
    ],
    format: rate,
    max: undefined,
  },
  { title: t("history.disk"), series: [{ key: "diskUsed" as const, label: t("history.used"), color: "var(--chart-5)" }], format: formatBytes, max: diskTotal.value || undefined },
]);
</script>

<template>
  <Card class="gap-3 card-elevated">
    <CardHeader class="flex flex-wrap items-start justify-between gap-2">
      <div class="grid gap-1">
        <CardTitle>{{ t("history.title") }}</CardTitle>
        <CardDescription>{{ t("history.description") }}</CardDescription>
      </div>
      <RangePicker v-model="metrics.range" :label="t('history.range')" />
    </CardHeader>
    <CardContent>
      <p v-if="metrics.historyError" class="text-sm text-destructive" role="alert">{{ metrics.historyError }}</p>
      <div v-else class="grid gap-x-6 gap-y-3 sm:grid-cols-2">
        <div v-for="chart in charts" :key="chart.title" class="grid min-w-0 grid-cols-1 gap-1">
          <h3 class="text-xs font-medium text-muted-foreground">{{ chart.title }}</h3>
          <Skeleton v-if="!metrics.history" class="h-[5.5rem] w-full" />
          <MetricChart
            v-else
            class="h-[5.5rem]"
            :points="points"
            :series="chart.series"
            :format="chart.format"
            :tick="tick"
            :time="time"
            :max="chart.max"
          />
        </div>
      </div>
    </CardContent>
  </Card>
</template>
