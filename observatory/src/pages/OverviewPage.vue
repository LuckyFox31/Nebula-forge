<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import ActionStatus from "@/components/ActionStatus.vue";
import AppHeader from "@/components/AppHeader.vue";
import NewProto from "@/components/NewProto.vue";
import ProtoCard from "@/components/ProtoCard.vue";
import SessionControl from "@/components/SessionControl.vue";
import ServerResources from "@/components/ServerResources.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { NURSERY } from "../../shared/activity";
import { useActionsStore } from "@/stores/actions";
import { useMetricsStore } from "@/stores/metrics";
import { useProtosStore } from "@/stores/protos";

const protos = useProtosStore();
const metrics = useMetricsStore();
const actions = useActionsStore();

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
      <ServerResources />

      <Card v-if="protos.nursery" class="gap-4">
        <CardHeader>
          <CardTitle class="text-lg">Nursery</CardTitle>
          <CardDescription>
            Nursery in the Claude app: ask it for a new Proto. Nebula keeps it running: it cannot be stopped.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <SessionControl :name="NURSERY" :session="protos.nursery.session" />
        </CardContent>
      </Card>

      <div class="mt-4 flex items-baseline justify-between gap-2">
        <h2 class="text-2xl font-semibold tracking-tight">Protos</h2>
        <span v-if="protos.protos && !protos.connected" class="text-sm text-muted-foreground" role="status">
          Reconnecting…
        </span>
      </div>
      <p v-if="protos.error" class="text-sm text-destructive" role="alert">{{ protos.error }}</p>
      <!-- A deleted Proto has no card left: its deletion shows here. -->
      <ActionStatus v-if="actions.lifecycle && actions.lifecycle.target.action !== 'create'" :state="actions.lifecycle" />

      <NewProto />

      <p v-if="protos.protos === null && !protos.error" class="text-sm text-muted-foreground" role="status">
        Reading the state of the Protos…
      </p>
      <Card v-else-if="protos.protos?.length === 0" class="border-dashed shadow-none">
        <CardHeader>
          <CardTitle>No Protos yet</CardTitle>
          <CardDescription>Create one above, or ask the Nursery in the Claude app: it shows here at once.</CardDescription>
        </CardHeader>
      </Card>
      <div v-else class="grid gap-4 sm:grid-cols-2">
        <ProtoCard
          v-for="proto in protos.protos"
          :key="proto.name"
          :proto="proto"
          :metrics="metrics.protoMetrics(proto.name)"
        />
      </div>
    </main>
  </div>
</template>
