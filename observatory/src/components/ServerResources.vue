<script setup lang="ts">
import { computed } from "vue";
import MetricChart from "@/components/MetricChart.vue";
import MetricTile from "@/components/MetricTile.vue";
import RangePicker from "@/components/RangePicker.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatBytes, formatPercent, formatShare, formatTick, formatTime } from "@/lib/format";
import { useMetricsStore } from "@/stores/metrics";

const metrics = useMetricsStore();
const server = computed(() => metrics.latest?.server);
const points = computed(() => metrics.history?.server ?? []);
const memoryTotal = computed(() => Math.max(0, ...points.value.map((point) => point.memoryTotal)));
const diskTotal = computed(() => Math.max(0, ...points.value.map((point) => point.diskTotal)));
const tick = (at: number) => formatTick(at, metrics.range);
const time = (at: number) => formatTime(at, metrics.range);
const rate = (bytes: number) => `${formatBytes(bytes)}/s`;
const sampledAt = computed(() =>
  metrics.latest ? new Date(metrics.latest.at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "",
);
</script>

<template>
  <section class="flex flex-col gap-4" aria-labelledby="server-title">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h2 id="server-title" class="text-2xl font-semibold tracking-tight">Server</h2>
      <span v-if="metrics.latest" class="text-sm text-muted-foreground" role="status">
        <template v-if="!metrics.connected">Reconnecting…</template>
        <template v-else>Sampled at {{ sampledAt }}</template>
      </span>
    </div>

    <p v-if="!server" class="text-sm text-muted-foreground" role="status">
      Collecting the first sample: the Observatory samples once a minute.
    </p>
    <template v-else>
      <div class="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricTile label="CPU" :value="formatPercent(server.cpu)" detail="of all cores" />
        <MetricTile
          label="Memory"
          :value="formatShare(server.memoryUsed, server.memoryTotal)"
          :detail="`${formatBytes(server.memoryUsed)} of ${formatBytes(server.memoryTotal)}`"
        />
        <MetricTile
          label="Disk"
          :value="formatShare(server.diskUsed, server.diskTotal)"
          :detail="`${formatBytes(server.diskUsed)} of ${formatBytes(server.diskTotal)}`"
        />
        <MetricTile
          label="Network"
          :value="`↓ ${rate(server.networkReceived)}`"
          :detail="`↑ ${rate(server.networkSent)}`"
        />
      </div>
      <p v-if="metrics.latest?.error" class="text-sm text-destructive" role="alert">
        Docker cannot tell what the Protos use: {{ metrics.latest.error }}
      </p>

      <Card class="gap-4">
        <CardHeader>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="grid gap-1.5">
              <CardTitle>History</CardTitle>
              <CardDescription>One sample a minute, kept 7 days.</CardDescription>
            </div>
            <RangePicker v-model="metrics.range" />
          </div>
        </CardHeader>
        <CardContent>
          <p v-if="metrics.historyError" class="text-sm text-destructive" role="alert">{{ metrics.historyError }}</p>
          <p v-else-if="!metrics.history" class="text-sm text-muted-foreground" role="status">Reading the history…</p>
          <div v-else class="grid gap-6 md:grid-cols-2">
            <div class="grid gap-2">
              <h3 class="text-sm font-medium">CPU</h3>
              <MetricChart
                :points="points"
                :series="[{ key: 'cpu', label: 'CPU', color: 'var(--chart-1)' }]"
                :format="formatPercent"
                :tick="tick"
                :time="time"
                :max="1"
              />
            </div>
            <div class="grid gap-2">
              <h3 class="text-sm font-medium">Memory</h3>
              <MetricChart
                :points="points"
                :series="[{ key: 'memoryUsed', label: 'Used', color: 'var(--chart-2)' }]"
                :format="formatBytes"
                :tick="tick"
                :time="time"
                :max="memoryTotal || undefined"
              />
            </div>
            <div class="grid gap-2">
              <h3 class="text-sm font-medium">Network</h3>
              <MetricChart
                :points="points"
                :series="[
                  { key: 'networkReceived', label: 'Received', color: 'var(--chart-3)' },
                  { key: 'networkSent', label: 'Sent', color: 'var(--chart-4)' },
                ]"
                :format="rate"
                :tick="tick"
                :time="time"
              />
            </div>
            <div class="grid gap-2">
              <h3 class="text-sm font-medium">Disk</h3>
              <MetricChart
                :points="points"
                :series="[{ key: 'diskUsed', label: 'Used', color: 'var(--chart-5)' }]"
                :format="formatBytes"
                :tick="tick"
                :time="time"
                :max="diskTotal || undefined"
              />
            </div>
          </div>
        </CardContent>
      </Card>
    </template>
  </section>
</template>
