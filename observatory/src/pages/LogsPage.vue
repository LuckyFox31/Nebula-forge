<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { ArrowLeft } from "@lucide/vue";
import LogViewer from "@/components/LogViewer.vue";

const route = useRoute();
const proto = computed(() => String(route.params.name));
const service = computed(() => String(route.params.service));
</script>

<template>
  <!-- The height of the screen: the logs scroll on their own, under the filter and the pause. -->
  <div class="mx-auto flex h-[calc(100dvh-7rem)] w-full max-w-5xl flex-col">

    <div class="flex min-h-0 flex-1 flex-col gap-3">
      <RouterLink
        :to="{ name: 'proto', params: { name: proto } }"
        class="flex w-fit items-center gap-1 text-sm text-muted-foreground hover:underline"
      >
        <ArrowLeft class="size-4" aria-hidden="true" />
        {{ proto }}
      </RouterLink>
      <h1 class="text-2xl font-semibold tracking-tight break-all">Logs of {{ service }}</h1>
      <!-- Another service, another stream: the viewer starts again. -->
      <LogViewer :key="`${proto}/${service}`" :proto="proto" :service="service" />
    </div>
  </div>
</template>
