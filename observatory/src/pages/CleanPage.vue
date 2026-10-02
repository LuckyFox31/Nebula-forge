<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Eraser, RefreshCw } from "@lucide/vue";
import { DOCKER_DISK } from "../../shared/activity";
import type { CleanEstimate } from "../../shared/docker";
import ActionStatus from "@/components/ActionStatus.vue";
import AppHeader from "@/components/AppHeader.vue";
import MetricTile from "@/components/MetricTile.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { useActionsStore } from "@/stores/actions";

// Frees the disk of Docker in full knowledge: the space a clean would free first, then the clean,
// which never touches a volume.
const actions = useActionsStore();
const estimate = ref<CleanEstimate | null>(null);
const loading = ref(false);
const error = ref("");
const busy = computed(() => actions.running(DOCKER_DISK));
const state = computed(() => {
  const last = actions.states[DOCKER_DISK];
  return last?.target.action === "docker-clean" ? last : undefined;
});

async function load() {
  loading.value = true;
  error.value = "";
  try {
    estimate.value = (await api<{ estimate: CleanEstimate }>("/docker/clean")).estimate;
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

async function clean() {
  if (busy.value) return;
  await actions.runOnDisk("docker-clean");
  // What is left to free: nothing, or what a stopped container still held.
  await load();
}

function count(value: number, one: string, many: string): string {
  return `${value} ${value === 1 ? one : many}`;
}

onMounted(load);
</script>

<template>
  <div class="mx-auto flex min-h-dvh w-full max-w-5xl flex-col">
    <AppHeader />

    <main class="flex flex-1 flex-col gap-4 px-4 py-6">
      <div class="flex items-center justify-between gap-2">
        <h1 class="text-2xl font-semibold tracking-tight">Clean up Docker</h1>
        <Button variant="outline" size="sm" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" aria-hidden="true" />
          Refresh
        </Button>
      </div>
      <p class="text-sm text-muted-foreground">
        Removes the images no container uses, the stopped containers and the build cache. A stopped Proto
        loses what its containers wrote outside its volumes: its next start creates them again. Volumes, and
        the databases they hold, are never touched: see Volumes.
      </p>
      <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>

      <p v-if="estimate === null && !error" class="text-sm text-muted-foreground" role="status">
        Reading the disk of Docker…
      </p>
      <Card v-else-if="estimate" class="gap-4">
        <CardHeader>
          <CardTitle>{{ formatBytes(estimate.total) }} to free</CardTitle>
          <CardDescription>
            As Docker counts it. An image only a stopped container uses stays: it goes at the next clean.
          </CardDescription>
        </CardHeader>
        <CardContent class="grid gap-4">
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <MetricTile
              label="Unused images"
              :value="formatBytes(estimate.images.bytes)"
              :detail="count(estimate.images.count, 'image', 'images')"
            />
            <MetricTile
              label="Stopped containers"
              :value="formatBytes(estimate.containers.bytes)"
              :detail="count(estimate.containers.count, 'container', 'containers')"
            />
            <MetricTile
              label="Build cache"
              :value="formatBytes(estimate.build_cache.bytes)"
              :detail="count(estimate.build_cache.count, 'entry', 'entries')"
            />
          </div>
          <Button class="w-fit" :disabled="busy || loading" @click="clean">
            <Eraser aria-hidden="true" />
            Clean, free {{ formatBytes(estimate.total) }}
          </Button>
          <ActionStatus v-if="state" :state="state" />
        </CardContent>
      </Card>
    </main>
  </div>
</template>
