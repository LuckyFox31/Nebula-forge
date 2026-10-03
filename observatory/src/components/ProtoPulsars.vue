<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { RouterLink } from "vue-router";
import { ChevronRight, RefreshCw } from "@lucide/vue";
import type { PulsarsState } from "../../shared/pulsars";
import StateBadge from "@/components/StateBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, errorMessage } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import { pulseStatusLabel } from "@/lib/pulses";

// The Pulsars of a Proto: its tasks run on a schedule in a clone of it, each with its last Pulse and
// when it next runs. Read when the page opens, and on demand: the timers run them, not the Observatory.
const props = defineProps<{ name: string }>();

const state = ref<PulsarsState | null>(null);
const loading = ref(false);
const error = ref("");

async function load() {
  loading.value = true;
  error.value = "";
  try {
    state.value = await api<PulsarsState>(`/protos/${encodeURIComponent(props.name)}/pulsars`);
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

onMounted(load);
watch(() => props.name, load);
</script>

<template>
  <Card class="gap-4">
    <CardHeader>
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="grid gap-1.5">
          <CardTitle>Pulsars</CardTitle>
          <CardDescription>Tasks run on a schedule in a throwaway clone of the Proto, never in its folder.</CardDescription>
        </div>
        <Button variant="outline" size="sm" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" aria-hidden="true" />
          Refresh
        </Button>
      </div>
    </CardHeader>
    <CardContent class="grid gap-3">
      <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>
      <p v-if="state?.paused" class="rounded-lg border border-amber-500/40 p-3 text-sm" role="status">
        All the Pulsars are paused: each Pulse is skipped until they are resumed.
      </p>

      <p v-if="state === null && !error" class="text-sm text-muted-foreground" role="status">Reading the Pulsars…</p>
      <p v-else-if="state?.pulsars.length === 0" class="text-sm text-muted-foreground">
        No Pulsars yet: ask the Claude session of {{ name }}, or the Nursery, to create one.
      </p>
      <ul v-else-if="state" class="divide-y">
        <li v-for="pulsar in state.pulsars" :key="pulsar.name">
          <RouterLink
            :to="{ name: 'pulsar', params: { name, pulsar: pulsar.name } }"
            class="-mx-2 flex items-center gap-2 rounded-md px-2 py-3 hover:bg-accent"
          >
            <div class="grid min-w-0 flex-1 gap-1.5">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-medium break-all">{{ pulsar.name }}</span>
                <Badge variant="secondary">{{ pulsar.kind }}</Badge>
                <Badge v-if="pulsar.modify" variant="secondary">draft PR</Badge>
                <StateBadge v-if="!pulsar.enabled" state="paused" label="Paused" />
              </div>
              <code class="text-xs break-all text-muted-foreground">{{ pulsar.schedule }}</code>
              <div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
                <span v-if="pulsar.lastPulse" class="flex flex-wrap items-center gap-1.5">
                  Last:
                  <StateBadge :state="pulsar.lastPulse.status" :label="pulseStatusLabel(pulsar.lastPulse.status)" />
                  <time :datetime="pulsar.lastPulse.started">{{ formatMoment(pulsar.lastPulse.started) }}</time>
                </span>
                <span v-else>No Pulse yet</span>
                <span v-if="pulsar.next">
                  Next: <time :datetime="pulsar.next">{{ formatMoment(pulsar.next) }}</time>
                </span>
              </div>
            </div>
            <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span class="sr-only">Pulses of {{ pulsar.name }}</span>
          </RouterLink>
        </li>
      </ul>
    </CardContent>
  </Card>
</template>
