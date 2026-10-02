<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import AppHeader from "@/components/AppHeader.vue";
import ProtoCard from "@/components/ProtoCard.vue";
import ServerMetrics from "@/components/ServerMetrics.vue";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useMetricsStore } from "@/stores/metrics";
import { useProtosStore } from "@/stores/protos";

const protos = useProtosStore();
const metrics = useMetricsStore();

onMounted(() => {
  protos.listen();
  metrics.listen();
});
onUnmounted(() => {
  protos.stop();
  metrics.stop();
});
</script>

<template>
  <div class="mx-auto flex min-h-dvh w-full max-w-5xl flex-col">
    <AppHeader />

    <main class="flex flex-1 flex-col gap-4 px-4 py-6">
      <h1 class="sr-only">Overview</h1>
      <ServerMetrics />

      <div class="mt-4 flex items-baseline justify-between gap-2">
        <h2 class="text-2xl font-semibold tracking-tight">Protos</h2>
        <span v-if="protos.protos && !protos.connected" class="text-sm text-muted-foreground" role="status">
          Reconnecting…
        </span>
      </div>
      <p v-if="protos.error" class="text-sm text-destructive" role="alert">{{ protos.error }}</p>

      <p v-if="protos.protos === null && !protos.error" class="text-sm text-muted-foreground" role="status">
        Reading the state of the Protos…
      </p>
      <Card v-else-if="protos.protos?.length === 0" class="border-dashed shadow-none">
        <CardHeader>
          <CardTitle>No Protos yet</CardTitle>
          <CardDescription>Ask the Nursery in the Claude app to create one: it shows here at once.</CardDescription>
        </CardHeader>
      </Card>
      <div v-else class="grid gap-4 sm:grid-cols-2">
        <ProtoCard
          v-for="proto in protos.protos"
          :key="proto.name"
          :proto="proto"
          :metrics="metrics.latest?.protos.find((candidate) => candidate.name === proto.name)"
        />
      </div>
    </main>
  </div>
</template>
