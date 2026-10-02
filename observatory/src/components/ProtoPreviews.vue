<script setup lang="ts">
import { computed, ref } from "vue";
import { Plus, X } from "@lucide/vue";
import { PREVIEW_ACTIONS } from "../../shared/activity";
import type { PreviewProposal, Proto } from "../../shared/protos";
import ActionStatus from "@/components/ActionStatus.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";

// The Previews of a Proto: open one, remove one, or expose a service on the subdomain and the port
// the CLI proposes, both editable. The CLI checks them: its refusal shows as is.
const props = defineProps<{ proto: Proto }>();

const actions = useActionsStore();
const busy = computed(() => actions.running(props.proto.name));
const state = computed(() => {
  const last = actions.states[props.proto.name];
  return last && (PREVIEW_ACTIONS as readonly string[]).includes(last.target.action) ? last : undefined;
});

const open = ref(false);
const service = ref("");
const subdomain = ref("");
const port = ref("");
const proposal = ref<PreviewProposal | null>(null);
const proposalError = ref("");
const proposing = ref(false);
// The service whose proposal is awaited: a slower answer for a service chosen before is dropped.
let asked = "";

async function choose(name: string) {
  service.value = name;
  proposal.value = null;
  proposalError.value = "";
  if (!name) return;
  asked = name;
  proposing.value = true;
  const base = `/protos/${encodeURIComponent(props.proto.name)}/services/${encodeURIComponent(name)}`;
  try {
    const answer = await api<{ proposal: PreviewProposal }>(`${base}/preview`);
    if (asked !== name) return;
    proposal.value = answer.proposal;
    subdomain.value = answer.proposal.subdomain;
    port.value = answer.proposal.port === null ? "" : String(answer.proposal.port);
  } catch (error) {
    if (asked === name) proposalError.value = errorMessage(error);
  } finally {
    if (asked === name) proposing.value = false;
  }
}

function start() {
  open.value = true;
  const exposed = new Set(props.proto.previews.map((preview) => preview.service));
  // The first service not exposed yet, else the first one: exposing it again changes it.
  const first = props.proto.services.find((candidate) => !exposed.has(candidate.name)) ?? props.proto.services[0];
  void choose(first?.name ?? "");
}

function close() {
  open.value = false;
  asked = "";
  proposal.value = null;
  proposalError.value = "";
}

const canExpose = computed(
  () => !busy.value && proposal.value !== null && subdomain.value.trim() !== "" && /^\d+$/.test(port.value.trim()),
);

async function expose() {
  if (!canExpose.value) return;
  const exposed = await actions.run(props.proto.name, "expose", service.value, {
    subdomain: subdomain.value.trim(),
    port: Number(port.value.trim()),
  });
  if (exposed) close();
}

function unexpose(name: string) {
  void actions.run(props.proto.name, "unexpose", name);
}
</script>

<template>
  <Card class="gap-4">
    <CardHeader>
      <CardTitle>Previews</CardTitle>
      <CardDescription>Served behind Cloudflare Access.</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-4">
      <p v-if="proto.previews.length === 0" class="text-sm text-muted-foreground">None exposed.</p>
      <ul v-else class="divide-y">
        <li v-for="preview in proto.previews" :key="preview.url" class="flex items-center justify-between gap-2 py-2">
          <span class="grid min-w-0 gap-0.5">
            <a :href="preview.url" target="_blank" rel="noopener noreferrer" class="break-all font-medium hover:underline">
              {{ preview.url }}
            </a>
            <span class="text-sm text-muted-foreground">
              {{ preview.service ?? "route not made by nebula" }}<template v-if="preview.port">, port {{ preview.port }}</template>
            </span>
          </span>
          <!-- A route of an override that nebula did not generate is the user's: nebula never removes it. -->
          <Button
            v-if="preview.service"
            variant="ghost"
            size="icon"
            class="size-8 shrink-0"
            :disabled="busy"
            :title="`Unexpose ${preview.service}`"
            @click="unexpose(preview.service)"
          >
            <X aria-hidden="true" />
            <span class="sr-only">Unexpose {{ preview.service }}</span>
          </Button>
        </li>
      </ul>

      <ActionStatus v-if="state" :state="state" />

      <!-- Without a compose file, there is no service to expose yet. -->
      <template v-if="proto.services.length > 0">
        <Button v-if="!open" variant="outline" size="sm" class="w-fit" @click="start">
          <Plus aria-hidden="true" />
          Expose a service
        </Button>

        <form v-else class="grid gap-4 rounded-lg border p-4" @submit.prevent="expose">
          <div class="grid gap-2">
            <Label for="preview-service">Service</Label>
            <select
              id="preview-service"
              :value="service"
              class="h-10 w-full rounded-md border border-input bg-transparent px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
              @change="choose(($event.target as HTMLSelectElement).value)"
            >
              <option v-for="candidate in proto.services" :key="candidate.name" :value="candidate.name">
                {{ candidate.name }}
              </option>
            </select>
          </div>

          <p v-if="proposing" class="text-sm text-muted-foreground" role="status">Reading what nebula proposes…</p>
          <p v-else-if="proposalError" class="text-sm break-words whitespace-pre-line text-destructive" role="alert">
            {{ proposalError }}
          </p>

          <template v-if="proposal">
            <p v-if="proposal.exposed" class="text-sm text-muted-foreground">
              Already exposed: exposing it again changes its subdomain or its port.
            </p>
            <div class="grid gap-2">
              <Label for="preview-subdomain">Subdomain</Label>
              <div class="flex items-center gap-2">
                <Input
                  id="preview-subdomain"
                  v-model="subdomain"
                  autocapitalize="none"
                  autocomplete="off"
                  spellcheck="false"
                  required
                />
                <span class="shrink-0 text-sm text-muted-foreground">.{{ proposal.domain }}</span>
              </div>
              <p
                v-if="proposal.subdomain_error && subdomain.trim() === proposal.subdomain"
                class="text-sm break-words text-amber-600 dark:text-amber-400"
              >
                {{ proposal.subdomain_error }}
              </p>
            </div>
            <div class="grid gap-2">
              <Label for="preview-port">Port inside its container</Label>
              <Input id="preview-port" v-model="port" inputmode="numeric" autocomplete="off" required />
              <p class="text-sm text-muted-foreground">
                <template v-if="proposal.ports.length > 0">Declared by the service: {{ proposal.ports.join(", ") }}.</template>
                <template v-else>The service declares none: type the port it listens on.</template>
              </p>
            </div>
          </template>

          <div class="flex flex-wrap gap-2">
            <Button type="submit" size="sm" :disabled="!canExpose">Expose</Button>
            <Button type="button" variant="ghost" size="sm" @click="close">Cancel</Button>
          </div>
        </form>
      </template>
    </CardContent>
  </Card>
</template>
