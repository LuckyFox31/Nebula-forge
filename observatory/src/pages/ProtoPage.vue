<script setup lang="ts">
import { computed, onMounted, onUnmounted } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { ArrowLeft, RotateCw, ScrollText } from "@lucide/vue";
import AppHeader from "@/components/AppHeader.vue";
import ProtoActions from "@/components/ProtoActions.vue";
import ProtoLinks from "@/components/ProtoLinks.vue";
import ProtoResources from "@/components/ProtoResources.vue";
import ProtoStatus from "@/components/ProtoStatus.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useActionsStore } from "@/stores/actions";
import { useMetricsStore } from "@/stores/metrics";
import { useProtosStore } from "@/stores/protos";

const route = useRoute();
const protos = useProtosStore();
const name = computed(() => String(route.params.name));
const proto = computed(() => protos.protos?.find((candidate) => candidate.name === name.value));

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
      <RouterLink :to="{ name: 'overview' }" class="flex w-fit items-center gap-1 text-sm text-muted-foreground hover:underline">
        <ArrowLeft class="size-4" aria-hidden="true" />
        Protos
      </RouterLink>
      <p v-if="protos.error" class="text-sm text-destructive" role="alert">{{ protos.error }}</p>

      <p v-if="protos.protos === null && !protos.error" class="text-sm text-muted-foreground" role="status">
        Reading the state of {{ name }}…
      </p>
      <Card v-else-if="protos.protos && !proto" class="border-dashed shadow-none">
        <CardHeader>
          <CardTitle>No Proto named {{ name }}</CardTitle>
          <CardDescription>It may have been deleted.</CardDescription>
        </CardHeader>
      </Card>

      <template v-else-if="proto">
        <div class="flex flex-wrap items-center gap-3">
          <h1 class="text-2xl font-semibold tracking-tight">{{ proto.name }}</h1>
          <ProtoStatus :status="proto.status" />
          <span v-if="!protos.connected" class="text-sm text-muted-foreground" role="status">Reconnecting…</span>
        </div>
        <ProtoLinks :proto="proto" />
        <!-- Without a compose file, Docker has nothing to start yet. -->
        <ProtoActions v-if="proto.services.length > 0" :proto="proto" />

        <ProtoResources :name="proto.name" />

        <Card class="gap-4">
          <CardHeader>
            <CardTitle>Services</CardTitle>
            <CardDescription>From the compose file of the Proto.</CardDescription>
          </CardHeader>
          <CardContent>
            <p v-if="proto.error" class="text-sm text-destructive" role="alert">{{ proto.error }}</p>
            <p v-else-if="proto.services.length === 0" class="text-sm text-muted-foreground">
              No compose file yet: its Claude session sets up the stack.
            </p>
            <ul v-else class="divide-y">
              <li v-for="service in proto.services" :key="service.name" class="flex items-center justify-between gap-2 py-2">
                <span class="font-medium">{{ service.name }}</span>
                <span class="flex items-center gap-2">
                  <Badge v-if="service.health" variant="secondary">{{ service.health }}</Badge>
                  <StateBadge :state="service.state" />
                  <Button as-child variant="ghost" size="icon" class="size-8" :title="`Logs of ${service.name}`">
                    <RouterLink :to="{ name: 'logs', params: { name: proto.name, service: service.name } }">
                      <ScrollText aria-hidden="true" />
                      <span class="sr-only">Logs of {{ service.name }}</span>
                    </RouterLink>
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    class="size-8"
                    :disabled="actions.running(proto.name)"
                    :title="`Restart ${service.name}`"
                    @click="actions.run(proto.name, 'restart', service.name)"
                  >
                    <RotateCw aria-hidden="true" />
                    <span class="sr-only">Restart {{ service.name }}</span>
                  </Button>
                </span>
              </li>
            </ul>
          </CardContent>
        </Card>

        <Card class="gap-4">
          <CardHeader>
            <CardTitle>Previews</CardTitle>
            <CardDescription>Served behind Cloudflare Access.</CardDescription>
          </CardHeader>
          <CardContent>
            <p v-if="proto.previews.length === 0" class="text-sm text-muted-foreground">None exposed.</p>
            <ul v-else class="divide-y">
              <li v-for="preview in proto.previews" :key="preview.url" class="flex flex-wrap items-center justify-between gap-2 py-2">
                <a :href="preview.url" target="_blank" rel="noopener noreferrer" class="break-all font-medium hover:underline">
                  {{ preview.url }}
                </a>
                <span class="text-sm text-muted-foreground">
                  {{ preview.service ?? "route not made by nebula" }}<template v-if="preview.port">, port {{ preview.port }}</template>
                </span>
              </li>
            </ul>
          </CardContent>
        </Card>

        <Card class="gap-4">
          <CardHeader>
            <CardTitle>Claude session</CardTitle>
            <CardDescription>claude-rc@{{ proto.name }}, in the Claude app.</CardDescription>
          </CardHeader>
          <CardContent>
            <Badge variant="outline">{{ proto.session }}</Badge>
          </CardContent>
        </Card>
      </template>
    </main>
  </div>
</template>
