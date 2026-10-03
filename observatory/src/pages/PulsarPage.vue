<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { ArrowLeft, ChevronDown, GitPullRequest, Pause, Pencil, Play, RefreshCw, Rocket, Trash2 } from "@lucide/vue";
import { type PulsarAction, pulsarKey } from "../../shared/activity";
import type { Pulsar, PulsarsState, PulseList, PulseReport, PulseSummary } from "../../shared/pulsars";
import ActionStatus from "@/components/ActionStatus.vue";
import AppHeader from "@/components/AppHeader.vue";
import PulsarForm from "@/components/PulsarForm.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, errorMessage } from "@/lib/api";
import { formatDuration, formatMoment } from "@/lib/format";
import { pulseStatusLabel } from "@/lib/pulses";
import { useActionsStore } from "@/stores/actions";

// A Pulsar and its Pulses of the last 90 days, newest first: each opens on its report. It is run now,
// paused, resumed, edited or deleted from here, through the CLI.
const route = useRoute();
const actions = useActionsStore();
const proto = computed(() => String(route.params.name));
const name = computed(() => String(route.params.pulsar));

// null until read; undefined once read without it: the Pulsar was deleted, its reports stay.
const pulsar = ref<Pulsar | null | undefined>(null);
const pulses = ref<PulseSummary[] | null>(null);
const allPaused = ref(false);
const loading = ref(false);
const error = ref("");

const editing = ref(false);
const confirmingDelete = ref(false);
const key = computed(() => pulsarKey(proto.value, name.value));
const busy = computed(() => actions.running(key.value));
// How the last action on the Pulsar went, but its edit and a creation of the same name, which their form shows.
const actionState = computed(() => {
  const last = actions.states[key.value];
  return last && last.target.action !== "pulsar-edit" && last.target.action !== "pulsar-create" ? last : undefined;
});

async function act(action: PulsarAction) {
  confirmingDelete.value = false;
  if (await actions.runOnPulsar(proto.value, name.value, action)) await load();
}

async function edited() {
  editing.value = false;
  await load();
}

// The reports opened, read once each.
const open = ref<string | null>(null);
const reports = reactive<Record<string, { report?: PulseReport; error?: string }>>({});

async function load() {
  loading.value = true;
  error.value = "";
  const base = `/protos/${encodeURIComponent(proto.value)}/pulsars`;
  try {
    const [state, history] = await Promise.all([
      api<PulsarsState>(base),
      api<PulseList>(`${base}/${encodeURIComponent(name.value)}/pulses`),
    ]);
    pulsar.value = state.pulsars.find((candidate) => candidate.name === name.value);
    allPaused.value = state.paused;
    pulses.value = history.pulses;
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

async function toggle(id: string) {
  open.value = open.value === id ? null : id;
  if (open.value === null || reports[id]?.report) return;
  reports[id] = {};
  try {
    reports[id] = { report: (await api<{ pulse: PulseReport }>(`/pulses/${encodeURIComponent(id)}`)).pulse };
  } catch (caught) {
    reports[id] = { error: errorMessage(caught) };
  }
}

/** Why a Pulse did not pass, in short: the reason of a skip, or the exit code of a failure. */
function failureDetail(pulse: PulseSummary): string | null {
  if (pulse.reason) return pulse.reason;
  if (pulse.exit_code !== null && pulse.exit_code !== 0) return `exit code ${pulse.exit_code}`;
  return null;
}

onMounted(load);
watch([proto, name], () => {
  editing.value = false;
  confirmingDelete.value = false;
  load();
});
</script>

<template>
  <div class="mx-auto flex min-h-dvh w-full max-w-5xl flex-col">
    <AppHeader />

    <main class="flex flex-1 flex-col gap-4 px-4 py-6">
      <RouterLink :to="{ name: 'proto', params: { name: proto } }" class="flex w-fit items-center gap-1 text-sm text-muted-foreground hover:underline">
        <ArrowLeft class="size-4" aria-hidden="true" />
        {{ proto }}
      </RouterLink>
      <div class="flex items-center justify-between gap-2">
        <h1 class="text-2xl font-semibold tracking-tight break-all">{{ name }}</h1>
        <Button variant="outline" size="sm" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" aria-hidden="true" />
          Refresh
        </Button>
      </div>
      <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>

      <PulsarForm v-if="pulsar && editing" :key="pulsar.name" :proto="proto" :pulsar="pulsar" @done="edited" @cancel="editing = false" />
      <Card v-else-if="pulsar" class="gap-4">
        <CardHeader>
          <div class="flex flex-wrap items-center gap-2">
            <Badge variant="secondary">{{ pulsar.kind }}</Badge>
            <StateBadge v-if="!pulsar.enabled" state="paused" label="Paused" />
          </div>
          <CardDescription>
            <code class="break-all">{{ pulsar.schedule }}</code>
            <template v-if="pulsar.next"> · next <time :datetime="pulsar.next">{{ formatMoment(pulsar.next) }}</time></template>
          </CardDescription>
        </CardHeader>
        <CardContent class="grid gap-3 text-sm">
          <pre class="max-h-48 overflow-auto rounded-md bg-muted p-3 text-xs break-words whitespace-pre-wrap">{{ pulsar.kind === "claude" ? pulsar.prompt : pulsar.command }}</pre>
          <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            <dt class="text-muted-foreground">Changes</dt>
            <dd>{{ pulsar.modify ? `draft pull request from pulsar/${pulsar.name}` : "none: read-only" }}</dd>
            <dt class="text-muted-foreground">Timeout</dt>
            <dd>{{ pulsar.timeout }} min</dd>
            <template v-if="pulsar.kind === 'claude'">
              <dt class="text-muted-foreground">Model</dt>
              <dd>{{ pulsar.model }}</dd>
              <dt class="text-muted-foreground">Max turns</dt>
              <dd>{{ pulsar.max_turns }}</dd>
            </template>
          </dl>
          <div class="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" :disabled="busy" @click="act('pulsar-run')">
              <Rocket aria-hidden="true" />
              Run now
            </Button>
            <Button v-if="pulsar.enabled" variant="outline" size="sm" :disabled="busy" @click="act('pulsar-pause')">
              <Pause aria-hidden="true" />
              Pause
            </Button>
            <Button v-else variant="outline" size="sm" :disabled="busy" @click="act('pulsar-resume')">
              <Play aria-hidden="true" />
              Resume
            </Button>
            <Button variant="outline" size="sm" :disabled="busy" @click="editing = true">
              <Pencil aria-hidden="true" />
              Edit
            </Button>
            <Button v-if="!confirmingDelete" variant="outline" size="sm" class="text-destructive" :disabled="busy" @click="confirmingDelete = true">
              <Trash2 aria-hidden="true" />
              Delete
            </Button>
          </div>
          <div v-if="confirmingDelete" class="grid gap-3 rounded-lg border border-destructive/40 p-4">
            <p>Delete the Pulsar {{ pulsar.name }}? Its timer stops for good; its reports stay 90 days.</p>
            <div class="flex flex-wrap gap-2">
              <Button variant="destructive" size="sm" :disabled="busy" @click="act('pulsar-delete')">Delete {{ pulsar.name }}</Button>
              <Button variant="ghost" size="sm" @click="confirmingDelete = false">Cancel</Button>
            </div>
          </div>
          <p v-if="allPaused" class="text-muted-foreground">All the Pulsars are paused: a Pulse run now is skipped, and noted.</p>
        </CardContent>
      </Card>
      <p v-else-if="pulsar === undefined" class="text-sm text-muted-foreground">
        No Pulsar {{ name }} on {{ proto }} any more: its reports stay 90 days.
      </p>
      <ActionStatus v-if="actionState" :state="actionState" />

      <h2 class="text-lg font-semibold">Pulses</h2>
      <p v-if="pulses === null && !error" class="text-sm text-muted-foreground" role="status">Reading the Pulses…</p>
      <Card v-else-if="pulses?.length === 0" class="border-dashed shadow-none">
        <CardHeader>
          <CardTitle>No Pulses yet</CardTitle>
          <CardDescription>A Pulse runs on the schedule of the Pulsar; each one leaves its report here, 90 days.</CardDescription>
        </CardHeader>
      </Card>
      <Card v-else-if="pulses" class="py-2">
        <CardContent>
          <ul class="divide-y">
            <li v-for="pulse in pulses" :key="pulse.id" class="py-1">
              <button
                type="button"
                class="-mx-2 flex w-[calc(100%+1rem)] items-center gap-2 rounded-md px-2 py-2 text-left hover:bg-accent"
                :aria-expanded="open === pulse.id"
                @click="toggle(pulse.id)"
              >
                <span class="grid min-w-0 flex-1 gap-1">
                  <span class="flex flex-wrap items-center gap-2">
                    <StateBadge :state="pulse.status" :label="pulseStatusLabel(pulse.status)" />
                    <time :datetime="pulse.started" class="text-sm">{{ formatMoment(pulse.started) }}</time>
                  </span>
                  <span class="flex flex-wrap gap-x-3 text-sm text-muted-foreground">
                    <span>{{ formatDuration(pulse.duration) }}</span>
                    <span v-if="pulse.turns !== null">{{ pulse.turns }} {{ pulse.turns === 1 ? "turn" : "turns" }}</span>
                    <span v-if="failureDetail(pulse)" class="break-all">{{ failureDetail(pulse) }}</span>
                    <span v-if="pulse.pull_request">pull request</span>
                  </span>
                </span>
                <ChevronDown class="size-4 shrink-0 text-muted-foreground transition-transform" :class="{ 'rotate-180': open === pulse.id }" aria-hidden="true" />
              </button>

              <div v-if="open === pulse.id" class="grid gap-3 pt-1 pb-3 text-sm">
                <p v-if="reports[pulse.id]?.error" class="text-destructive" role="alert">{{ reports[pulse.id]!.error }}</p>
                <p v-else-if="!reports[pulse.id]?.report" class="text-muted-foreground" role="status">Reading the report…</p>
                <template v-else>
                  <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
                    <dt class="text-muted-foreground">Status</dt>
                    <dd>{{ pulseStatusLabel(pulse.status) }}<template v-if="pulse.reason">: {{ pulse.reason }}</template></dd>
                    <dt class="text-muted-foreground">Started</dt>
                    <dd>{{ formatMoment(pulse.started) }}</dd>
                    <dt class="text-muted-foreground">Duration</dt>
                    <dd>{{ formatDuration(pulse.duration) }}</dd>
                    <template v-if="pulse.turns !== null">
                      <dt class="text-muted-foreground">Turns</dt>
                      <dd>{{ pulse.turns }}</dd>
                    </template>
                    <template v-if="pulse.exit_code !== null">
                      <dt class="text-muted-foreground">Exit code</dt>
                      <dd>{{ pulse.exit_code }}</dd>
                    </template>
                    <template v-if="pulse.clone">
                      <dt class="text-muted-foreground">Clone kept</dt>
                      <dd class="break-all"><code class="text-xs">{{ pulse.clone }}</code></dd>
                    </template>
                  </dl>
                  <Button v-if="pulse.pull_request" as="a" :href="pulse.pull_request" target="_blank" rel="noopener noreferrer" variant="outline" size="sm" class="w-fit">
                    <GitPullRequest aria-hidden="true" />
                    Draft pull request
                  </Button>
                  <div v-if="reports[pulse.id]!.report!.output" class="grid gap-1">
                    <h3 class="font-medium">{{ pulse.kind === "claude" ? "Final message of Claude" : "End of the output" }}</h3>
                    <pre class="max-h-96 overflow-auto rounded-md bg-muted p-3 text-xs break-words whitespace-pre-wrap">{{ reports[pulse.id]!.report!.output }}</pre>
                  </div>
                  <p v-else class="text-muted-foreground">No output.</p>
                </template>
              </div>
            </li>
          </ul>
        </CardContent>
      </Card>
    </main>
  </div>
</template>
