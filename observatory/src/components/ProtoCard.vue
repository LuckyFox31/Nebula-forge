<script setup lang="ts">
import { RouterLink } from "vue-router";
import { ChevronRight } from "@lucide/vue";
import type { ProtoMetrics } from "../../shared/metrics";
import type { Proto } from "../../shared/protos";
import ProtoLinks from "@/components/ProtoLinks.vue";
import ProtoStatus from "@/components/ProtoStatus.vue";
import SessionControl from "@/components/SessionControl.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatBytes, formatPercent } from "@/lib/format";

// metrics: what its running containers use, in the last sample; none when nothing runs.
const props = defineProps<{ proto: Proto; metrics?: ProtoMetrics }>();

function servicesSummary() {
  const { services, error } = props.proto;
  if (error) return "Docker cannot read its state";
  if (services.length === 0) return "No services yet";
  const running = services.filter((service) => service.state === "running").length;
  return `${running} of ${services.length} service${services.length === 1 ? "" : "s"} running`;
}
</script>

<template>
  <Card class="gap-4">
    <CardHeader>
      <div class="flex items-start justify-between gap-2">
        <CardTitle class="text-lg">
          <RouterLink :to="{ name: 'proto', params: { name: proto.name } }" class="flex items-center gap-1 hover:underline">
            {{ proto.name }}
            <ChevronRight class="size-4 text-muted-foreground" aria-hidden="true" />
          </RouterLink>
        </CardTitle>
        <ProtoStatus :status="proto.status" />
      </div>
      <CardDescription>
        {{ servicesSummary() }}
      </CardDescription>
    </CardHeader>
    <CardContent class="grid gap-3">
      <p v-if="metrics" class="text-sm tabular-nums">
        <span class="text-muted-foreground">CPU</span> {{ formatPercent(metrics.cpu) }}
        <span class="text-muted-foreground">· Memory</span> {{ formatBytes(metrics.memory) }}
      </p>
      <ProtoLinks :proto="proto" />
      <SessionControl :name="proto.name" :session="proto.session" />
    </CardContent>
  </Card>
</template>
