<script setup lang="ts">
import { onMounted, ref } from "vue";
import { RefreshCw } from "@lucide/vue";
import type { ActivityEntry } from "../../shared/activity";
import AppHeader from "@/components/AppHeader.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { actionLabel } from "@/lib/activity";
import { api, errorMessage } from "@/lib/api";

// Every action of the Observatory of the last 90 days, newest first.
const entries = ref<ActivityEntry[] | null>(null);
const loading = ref(false);
const error = ref("");

async function load() {
  loading.value = true;
  error.value = "";
  try {
    entries.value = (await api<{ entries: ActivityEntry[] }>("/activity")).entries;
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

function formatWhen(at: number): string {
  return new Date(at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

onMounted(load);
</script>

<template>
  <div class="mx-auto flex min-h-dvh w-full max-w-5xl flex-col">
    <AppHeader />

    <main class="flex flex-1 flex-col gap-4 px-4 py-6">
      <div class="flex items-center justify-between gap-2">
        <h1 class="text-2xl font-semibold tracking-tight">Activity</h1>
        <Button variant="outline" size="sm" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" aria-hidden="true" />
          Refresh
        </Button>
      </div>
      <p class="text-sm text-muted-foreground">Every action of the Observatory, kept 90 days.</p>
      <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>

      <p v-if="entries === null && !error" class="text-sm text-muted-foreground" role="status">Reading Activity…</p>
      <Card v-else-if="entries?.length === 0" class="border-dashed shadow-none">
        <CardHeader>
          <CardTitle>No actions yet</CardTitle>
          <CardDescription>Starting, stopping or restarting a Proto shows here.</CardDescription>
        </CardHeader>
      </Card>
      <Card v-else-if="entries" class="py-2">
        <CardContent>
          <ul class="divide-y">
            <li v-for="entry in entries" :key="entry.id" class="grid gap-1 py-3">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-medium">{{ actionLabel(entry) }}</span>
                <StateBadge :state="entry.result" :label="entry.result === 'succeeded' ? 'Succeeded' : 'Failed'" />
              </div>
              <time :datetime="new Date(entry.at).toISOString()" class="text-sm text-muted-foreground">
                {{ formatWhen(entry.at) }}
              </time>
              <p v-if="entry.error" class="break-words whitespace-pre-line text-sm text-destructive">{{ entry.error }}</p>
            </li>
          </ul>
        </CardContent>
      </Card>
    </main>
  </div>
</template>
