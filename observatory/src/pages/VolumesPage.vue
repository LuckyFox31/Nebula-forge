<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import { RefreshCw, Trash2 } from "@lucide/vue";
import { DOCKER_DISK } from "../../shared/activity";
import { inUse, type Volume } from "../../shared/docker";
import ActionStatus from "@/components/ActionStatus.vue";
import AppHeader from "@/components/AppHeader.vue";
import DeleteVolume from "@/components/DeleteVolume.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { useActionsStore } from "@/stores/actions";

// The volumes of Docker, with their Proto, size and status: delete one by its name, or purge the
// orphans once their list is shown.
const actions = useActionsStore();
const volumes = ref<Volume[] | null>(null);
const loading = ref(false);
const error = ref("");
const purging = ref(false);
const busy = computed(() => actions.running(DOCKER_DISK));
const orphans = computed(() => volumes.value?.filter((volume) => volume.status === "orphan") ?? []);
// The orphans shown when the purge was asked: only they go, whatever changed since.
const shown = ref<Volume[]>([]);
const state = computed(() => {
  const last = actions.states[DOCKER_DISK];
  return last && last.target.action !== "docker-clean" ? last : undefined;
});

async function load() {
  loading.value = true;
  error.value = "";
  try {
    volumes.value = (await api<{ volumes: Volume[] }>("/volumes")).volumes;
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

function askPurge() {
  shown.value = orphans.value;
  purging.value = true;
}

async function purge() {
  if (busy.value || shown.value.length === 0) return;
  const names = shown.value.map((volume) => volume.name);
  if (await actions.runOnDisk("volume-prune", names, { volumes: names })) purging.value = false;
  await load();
}

function total(list: Volume[]): string {
  return formatBytes(list.reduce((sum, volume) => sum + (volume.size ?? 0), 0));
}

function statusLabel(volume: Volume): string {
  if (volume.status === "orphan") return "Orphan";
  return inUse(volume) ? "In use" : "Used";
}

onMounted(load);
</script>

<template>
  <div class="mx-auto flex min-h-dvh w-full max-w-5xl flex-col">
    <AppHeader />

    <main class="flex flex-1 flex-col gap-4 px-4 py-6">
      <div class="flex items-center justify-between gap-2">
        <h1 class="text-2xl font-semibold tracking-tight">Volumes</h1>
        <Button variant="outline" size="sm" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" aria-hidden="true" />
          Refresh
        </Button>
      </div>
      <p class="text-sm text-muted-foreground">
        The data of the Protos, such as their databases. An orphan has no container and no Proto left.
      </p>
      <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>
      <ActionStatus v-if="state" :state="state" />

      <p v-if="volumes === null && !error" class="text-sm text-muted-foreground" role="status">Reading the volumes…</p>
      <Card v-else-if="volumes?.length === 0" class="border-dashed shadow-none">
        <CardHeader>
          <CardTitle>No volumes</CardTitle>
          <CardDescription>A Proto that declares a volume in its compose file creates it at its first start.</CardDescription>
        </CardHeader>
      </Card>

      <template v-else-if="volumes">
        <Card v-if="orphans.length" class="gap-4 border-destructive/40">
          <CardHeader>
            <CardTitle>{{ orphans.length }} orphan {{ orphans.length === 1 ? "volume" : "volumes" }}, {{ total(orphans) }}</CardTitle>
            <CardDescription>Left by deleted Protos, or by no Proto: no container has them.</CardDescription>
          </CardHeader>
          <CardContent class="grid gap-3">
            <Button v-if="!purging" variant="outline" size="sm" class="w-fit text-destructive" @click="askPurge">
              <Trash2 aria-hidden="true" />
              Purge the orphans
            </Button>
            <div v-else class="grid gap-3 rounded-lg border border-destructive/40 p-3">
              <p class="text-sm">These volumes, and the data they hold, are erased:</p>
              <ul class="grid list-disc gap-1 pl-5 text-sm">
                <li v-for="volume in shown" :key="volume.name" class="break-all">
                  {{ volume.name }}<span class="text-muted-foreground"> · {{ volume.size === null ? "size unknown" : formatBytes(volume.size) }}</span>
                </li>
              </ul>
              <p class="text-sm text-muted-foreground">The last backup keeps a copy of them.</p>
              <div class="flex flex-wrap gap-2">
                <Button variant="destructive" size="sm" :disabled="busy" @click="purge">
                  Purge {{ shown.length }} {{ shown.length === 1 ? "volume" : "volumes" }}
                </Button>
                <Button variant="ghost" size="sm" @click="purging = false">Cancel</Button>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card class="py-2">
          <CardContent>
            <ul class="divide-y">
              <li v-for="volume in volumes" :key="volume.name" class="grid gap-2 py-3">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <span class="font-medium break-all">{{ volume.name }}</span>
                  <StateBadge :state="inUse(volume) ? 'running' : volume.status" :label="statusLabel(volume)" />
                </div>
                <div class="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
                  <span>
                    Proto:
                    <RouterLink
                      v-if="volume.proto && volume.status === 'used'"
                      :to="{ name: 'proto', params: { name: volume.proto } }"
                      class="hover:underline"
                    >{{ volume.proto }}</RouterLink>
                    <template v-else>{{ volume.proto ? `${volume.proto} (deleted)` : "none" }}</template>
                  </span>
                  <span class="tabular-nums">{{ volume.size === null ? "Size unknown" : formatBytes(volume.size) }}</span>
                  <span v-if="volume.containers.length" class="break-all">
                    {{ volume.containers.map((container) => `${container.name} (${container.state})`).join(", ") }}
                  </span>
                </div>
                <DeleteVolume :volume="volume" @deleted="load" />
              </li>
            </ul>
          </CardContent>
        </Card>
      </template>
    </main>
  </div>
</template>
