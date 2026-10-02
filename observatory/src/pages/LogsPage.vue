<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { ArrowLeft } from "@lucide/vue";
import AppHeader from "@/components/AppHeader.vue";
import LogViewer from "@/components/LogViewer.vue";

const route = useRoute();
const proto = computed(() => String(route.params.name));
const service = computed(() => String(route.params.service));
</script>

<template>
  <!-- The height of the screen: the logs scroll on their own, under the filter and the pause. -->
  <div class="mx-auto flex h-dvh w-full max-w-5xl flex-col">
    <AppHeader />

    <main class="flex min-h-0 flex-1 flex-col gap-3 px-4 py-4">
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
    </main>
  </div>
</template>
