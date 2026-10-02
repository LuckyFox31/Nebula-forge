<script setup lang="ts">
import { computed } from "vue";
import MetricChart from "@/components/MetricChart.vue";
import MetricTile from "@/components/MetricTile.vue";
import RangePicker from "@/components/RangePicker.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatBytes, formatPercent, formatTick, formatTime } from "@/lib/format";
import { useMetricsStore } from "@/stores/metrics";

const props = defineProps<{ name: string }>();

const metrics = useMetricsStore();
// Absent from a sample: no container of the Proto was running.
const current = computed(() => metrics.latest?.protos.find((proto) => proto.name === props.name));
const points = computed(() => metrics.history?.protos[props.name] ?? []);
const tick = (at: number) => formatTick(at, metrics.range);
const time = (at: number) => formatTime(at, metrics.range);
</script>

<template>
  <Card class="gap-4">
    <CardHeader>
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="grid gap-1.5">
          <CardTitle>Resources</CardTitle>
          <CardDescription>Its running containers, sampled once a minute.</CardDescription>
        </div>
        <RangePicker v-model="metrics.range" />
      </div>
    </CardHeader>
    <CardContent class="grid gap-4">
      <p v-if="!metrics.latest" class="text-sm text-muted-foreground" role="status">
        Collecting the first sample: the Observatory samples once a minute.
      </p>
      <div v-else class="grid grid-cols-2 gap-3">
        <MetricTile label="CPU" :value="formatPercent(current?.cpu ?? 0)" detail="of the server" />
        <MetricTile label="Memory" :value="formatBytes(current?.memory ?? 0)" :detail="current ? undefined : 'nothing running'" />
      </div>
      <p v-if="metrics.historyError" class="text-sm text-destructive" role="alert">{{ metrics.historyError }}</p>
      <p v-else-if="metrics.history && points.length === 0" class="text-sm text-muted-foreground">
        Nothing ran in this range.
      </p>
      <div v-else-if="metrics.history" class="grid gap-6 md:grid-cols-2">
        <div class="grid gap-2">
          <h3 class="text-sm font-medium">CPU</h3>
          <MetricChart
            :points="points"
            :series="[{ key: 'cpu', label: 'CPU', color: 'var(--chart-1)' }]"
            :format="formatPercent"
            :tick="tick"
            :time="time"
          />
        </div>
        <div class="grid gap-2">
          <h3 class="text-sm font-medium">Memory</h3>
          <MetricChart
            :points="points"
            :series="[{ key: 'memory', label: 'Memory', color: 'var(--chart-2)' }]"
            :format="formatBytes"
            :tick="tick"
            :time="time"
          />
        </div>
      </div>
    </CardContent>
  </Card>
</template>
