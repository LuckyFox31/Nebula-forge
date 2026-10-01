<script setup lang="ts">
import { RouterLink } from "vue-router";
import { ChevronRight } from "@lucide/vue";
import type { Proto } from "../../shared/protos";
import ProtoLinks from "@/components/ProtoLinks.vue";
import ProtoStatus from "@/components/ProtoStatus.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const props = defineProps<{ proto: Proto }>();

function servicesSummary() {
  const { services, error } = props.proto;
  if (error) return "Docker Compose cannot read it";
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
        {{ servicesSummary() }} · Claude session {{ proto.session }}
      </CardDescription>
    </CardHeader>
    <CardContent>
      <ProtoLinks :proto="proto" />
    </CardContent>
  </Card>
</template>
