<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ExternalLink, LoaderCircle, Plus, X } from "@lucide/vue";
import type { PreviewProposal, Proto } from "../../../shared/protos";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";

// The Previews of a Proto beside the form that exposes a service, on the subdomain and the port the
// CLI proposes, both editable. The CLI checks them: its refusal shows in a notification, as is.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const actions = useActionsStore();
const busy = computed(() => actions.running(props.proto.name));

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

/** The first service not exposed yet, else the first one: exposing it again changes it. */
function firstService() {
  const exposed = new Set(props.proto.previews.map((preview) => preview.service));
  return (props.proto.services.find((candidate) => !exposed.has(candidate.name)) ?? props.proto.services[0])?.name ?? "";
}

watch(() => props.proto.name, () => void choose(firstService()), { immediate: true });

const canExpose = computed(
  () => !busy.value && proposal.value !== null && subdomain.value.trim() !== "" && /^\d+$/.test(port.value.trim()),
);

async function expose() {
  if (!canExpose.value) return;
  const exposed = await actions.run(props.proto.name, "expose", service.value, {
    subdomain: subdomain.value.trim(),
    port: Number(port.value.trim()),
  });
  if (exposed) void choose(firstService());
}
</script>

<template>
  <div class="grid grid-cols-1 gap-4 *:min-w-0 xl:grid-cols-[minmax(0,1fr)_24rem]">
    <Card class="gap-2 self-start py-4 card-elevated">
      <CardHeader>
        <CardTitle>{{ t("proto.previewsTitle") }}</CardTitle>
        <CardDescription>{{ t("proto.previewsDescription") }}</CardDescription>
      </CardHeader>
      <CardContent>
        <p v-if="proto.previews.length === 0" class="py-6 text-center text-sm text-muted-foreground">{{ t("previews.none") }}</p>
        <Table v-else>
          <TableHeader>
            <TableRow>
              <TableHead>URL</TableHead>
              <TableHead>{{ t("previews.service") }}</TableHead>
              <TableHead>{{ t("previews.portLabel") }}</TableHead>
              <TableHead class="w-12"><span class="sr-only">{{ t("common.actions") }}</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow v-for="preview in proto.previews" :key="preview.url">
              <TableCell>
                <a :href="preview.url" target="_blank" rel="noopener noreferrer" class="flex items-center gap-1.5 font-medium text-primary hover:underline">
                  {{ preview.url }}
                  <ExternalLink class="size-3.5" aria-hidden="true" />
                </a>
              </TableCell>
              <TableCell>{{ preview.service ?? t("previews.routeByHand") }}</TableCell>
              <TableCell class="tabular-nums">{{ preview.port ?? "—" }}</TableCell>
              <TableCell class="text-right">
                <!-- A route of an override that nebula did not generate is the user's: nebula never removes it. -->
                <Button
                  v-if="preview.service"
                  variant="ghost"
                  size="icon-sm"
                  class="text-destructive hover:text-destructive"
                  :disabled="busy"
                  :aria-label="t('previews.unexpose', { service: preview.service })"
                  @click="actions.run(proto.name, 'unexpose', preview.service)"
                >
                  <X />
                </Button>
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </CardContent>
    </Card>

    <Card class="gap-3 self-start card-elevated">
      <CardHeader>
        <CardTitle class="flex items-center gap-2">
          <Plus class="size-4 text-muted-foreground" aria-hidden="true" />
          {{ t("previews.exposeTitle") }}
        </CardTitle>
        <CardDescription>{{ t("previews.exposeDescription") }}</CardDescription>
      </CardHeader>
      <CardContent>
        <p v-if="proto.services.length === 0" class="text-sm text-muted-foreground">{{ t("previews.noService") }}</p>
        <form v-else class="grid gap-4" @submit.prevent="expose">
          <div class="grid gap-2">
            <Label for="preview-service">{{ t("previews.service") }}</Label>
            <select
              id="preview-service"
              :value="service"
              class="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
              @change="choose(($event.target as HTMLSelectElement).value)"
            >
              <option v-for="candidate in proto.services" :key="candidate.name" :value="candidate.name">{{ candidate.name }}</option>
            </select>
          </div>
          <p v-if="proposing" class="flex items-center gap-2 text-sm text-muted-foreground" role="status">
            <LoaderCircle class="size-4 animate-spin" aria-hidden="true" />
            {{ t("previews.proposing") }}
          </p>
          <p v-else-if="proposalError" class="text-sm break-words whitespace-pre-line text-destructive" role="alert">{{ proposalError }}</p>
          <template v-if="proposal">
            <p v-if="proposal.exposed" class="text-sm text-muted-foreground">{{ t("previews.alreadyExposed") }}</p>
            <div class="grid gap-2">
              <Label for="preview-subdomain">{{ t("previews.subdomain") }}</Label>
              <div class="flex items-center gap-2">
                <Input id="preview-subdomain" v-model="subdomain" autocapitalize="none" autocomplete="off" spellcheck="false" required />
                <span class="shrink-0 text-sm text-muted-foreground">.{{ proposal.domain }}</span>
              </div>
              <p v-if="proposal.subdomain_error && subdomain.trim() === proposal.subdomain" class="text-sm break-words text-warning">
                {{ proposal.subdomain_error }}
              </p>
            </div>
            <div class="grid gap-2">
              <Label for="preview-port">{{ t("previews.portLabel") }}</Label>
              <Input id="preview-port" v-model="port" inputmode="numeric" autocomplete="off" required />
              <p class="text-sm text-muted-foreground">
                {{ proposal.ports.length > 0 ? t("previews.declared", { ports: proposal.ports.join(", ") }) : t("previews.declaresNone") }}
              </p>
            </div>
          </template>
          <Button type="submit" class="w-fit" :disabled="!canExpose">
            <LoaderCircle v-if="busy" class="animate-spin" />
            {{ t("previews.expose") }}
          </Button>
        </form>
      </CardContent>
    </Card>
  </div>
</template>
