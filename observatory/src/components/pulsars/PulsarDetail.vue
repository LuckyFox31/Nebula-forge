<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { CalendarClock, GitPullRequest, LoaderCircle, Pause, Pencil, Play, Rocket, Trash2 } from "@lucide/vue";
import { type PulsarAction, pulsarKey } from "../../../shared/activity";
import type { Pulsar, PulseList, PulseSummary } from "../../../shared/pulsars";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import FadeScroll from "@/components/FadeScroll.vue";
import PulseFrieze from "@/components/pulsars/PulseFrieze.vue";
import PulseReportSheet from "@/components/pulsars/PulseReportSheet.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { formatDuration, formatMoment } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { scheduleInWords } from "@/lib/schedule-words";
import { pulseStatusLabel } from "@/lib/pulses";
import { useActionsStore } from "@/stores/actions";

// A Pulsar: its definition and its Planning in words, its actions, and its Pulses of the last 90 days
// as a frieze and a table; a Pulse opens its report in a side panel.
const props = defineProps<{ proto: string; pulsar: Pulsar; allPaused: boolean }>();
const emit = defineEmits<{ changed: []; edit: []; deleted: [] }>();
const { t } = useI18n();
const actions = useActionsStore();
const key = computed(() => pulsarKey(props.proto, props.pulsar.name));
const busy = computed(() => actions.running(key.value));
const pulses = ref<PulseSummary[] | null>(null);
const error = ref("");
const opened = ref<PulseSummary | null>(null);
const deleting = ref(false);
const phrase = computed(() => scheduleInWords(props.pulsar.schedule));

async function load() {
  try {
    const path = `/protos/${encodeURIComponent(props.proto)}/pulsars/${encodeURIComponent(props.pulsar.name)}/pulses`;
    pulses.value = (await api<PulseList>(path)).pulses;
    error.value = "";
  } catch (caught) {
    error.value = errorMessage(caught);
  }
}

async function act(action: PulsarAction) {
  if (!(await actions.runOnPulsar(props.proto, props.pulsar.name, action))) return;
  if (action === "pulsar-delete") {
    deleting.value = false;
    emit("deleted");
    return;
  }
  emit("changed");
  await load();
}

function openPulse(id: string) {
  opened.value = pulses.value?.find((pulse) => pulse.id === id) ?? null;
}

/** Why a Pulse did not pass, in short: the reason of a skip, or the exit code of a failure. */
function failureDetail(pulse: PulseSummary): string | null {
  if (pulse.reason) return pulse.reason;
  if (pulse.exit_code !== null && pulse.exit_code !== 0) return t("pulsars.exitCode", { code: pulse.exit_code });
  return null;
}

onMounted(load);
watch(() => props.pulsar.name, () => {
  pulses.value = null;
  opened.value = null;
  void load();
});
defineExpose({ load });
</script>

<template>
  <div class="grid content-start gap-4">
    <Card class="@container gap-4 card-elevated">
      <CardHeader class="flex flex-wrap items-start justify-between gap-3">
        <div class="grid min-w-0 gap-1.5">
          <CardTitle class="flex flex-wrap items-center gap-2 text-lg">
            <component :is="ICONS.pulsar" class="size-4 text-primary" aria-hidden="true" />
            {{ pulsar.name }}
            <Badge variant="secondary">{{ t(`pulsars.kinds.${pulsar.kind}`) }}</Badge>
            <Badge v-if="pulsar.modify" variant="secondary">{{ t("pulsars.draftPr") }}</Badge>
            <StateBadge v-if="!pulsar.enabled" state="paused" :label="t('pulsars.paused')" />
          </CardTitle>
          <CardDescription class="flex flex-wrap items-center gap-x-2 gap-y-1">
            <CalendarClock class="size-4" aria-hidden="true" />
            <span class="font-medium text-foreground">{{ phrase ?? t("planning.modes.advanced") }}</span>
            <code class="text-xs wrap-anywhere">{{ pulsar.schedule }}</code>
            <template v-if="pulsar.next">· {{ t("pulsars.next", { time: formatMoment(pulsar.next) }) }}</template>
          </CardDescription>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <LoaderCircle v-if="busy" class="size-4 animate-spin text-muted-foreground" aria-hidden="true" />
          <Button size="sm" :disabled="busy" @click="act('pulsar-run')">
            <Rocket />
            {{ t("pulsars.runNow") }}
          </Button>
          <Button v-if="pulsar.enabled" variant="outline" size="sm" :disabled="busy" @click="act('pulsar-pause')">
            <Pause />
            {{ t("pulsars.pause") }}
          </Button>
          <Button v-else variant="outline" size="sm" :disabled="busy" @click="act('pulsar-resume')">
            <Play />
            {{ t("pulsars.resume") }}
          </Button>
          <Button variant="outline" size="sm" :disabled="busy" @click="emit('edit')">
            <Pencil />
            {{ t("pulsars.edit") }}
          </Button>
          <Button variant="ghost" size="icon-sm" class="text-destructive hover:text-destructive" :disabled="busy" :aria-label="t('pulsars.deleteTitle', { name: pulsar.name })" @click="deleting = true">
            <Trash2 />
          </Button>
        </div>
      </CardHeader>
      <CardContent class="grid grid-cols-1 gap-4 *:min-w-0 @2xl:grid-cols-[minmax(0,1fr)_16rem]">
        <pre class="max-h-40 overflow-auto rounded-md border bg-muted/50 p-3 font-mono text-xs wrap-anywhere whitespace-pre-wrap">{{ pulsar.kind === "claude" ? pulsar.prompt : pulsar.command }}</pre>
        <dl class="grid content-start grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
          <dt class="text-muted-foreground">{{ t("pulsars.changes") }}</dt>
          <dd>{{ pulsar.modify ? t("pulsars.changesModify", { name: pulsar.name }) : t("pulsars.changesNone") }}</dd>
          <dt class="text-muted-foreground">{{ t("pulsars.timeout") }}</dt>
          <dd class="tabular-nums">{{ t("common.minutes", { n: pulsar.timeout }) }}</dd>
          <template v-if="pulsar.kind === 'claude'">
            <dt class="text-muted-foreground">{{ t("pulsars.model") }}</dt>
            <dd>{{ pulsar.model }}</dd>
            <dt class="text-muted-foreground">{{ t("pulsars.maxTurns") }}</dt>
            <dd class="tabular-nums">{{ pulsar.max_turns }}</dd>
          </template>
        </dl>
        <p v-if="allPaused" class="text-sm text-warning @2xl:col-span-2">{{ t("pulsars.pausedNote") }}</p>
      </CardContent>
    </Card>

    <Card class="gap-3 card-elevated">
      <CardHeader>
        <CardTitle class="flex items-center gap-2">
          <component :is="ICONS.pulse" class="size-4 text-muted-foreground" aria-hidden="true" />
          {{ t("pulsars.pulses") }}
        </CardTitle>
        <CardDescription>{{ t("pulsars.pulsesDescription") }}</CardDescription>
      </CardHeader>
      <CardContent class="grid gap-3">
        <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>
        <Skeleton v-else-if="pulses === null" class="h-40 w-full" />
        <p v-else-if="pulses.length === 0" class="py-6 text-center text-sm text-muted-foreground">{{ t("pulsars.noPulses") }}</p>
        <template v-else>
          <PulseFrieze :pulses="pulses" :selected="opened?.id" @open="openPulse" />
          <FadeScroll class="max-h-80">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{{ t("pulsars.started") }}</TableHead>
                  <TableHead>{{ t("pulsars.status") }}</TableHead>
                  <TableHead class="text-right">{{ t("pulsars.duration") }}</TableHead>
                  <TableHead><span class="sr-only">{{ t("pulsars.report") }}</span></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                <TableRow
                  v-for="pulse in pulses"
                  :key="pulse.id"
                  class="cursor-pointer"
                  :class="{ 'bg-muted': opened?.id === pulse.id }"
                  tabindex="0"
                  @click="opened = pulse"
                  @keydown.enter="opened = pulse"
                >
                  <TableCell class="tabular-nums"><time :datetime="pulse.started">{{ formatMoment(pulse.started) }}</time></TableCell>
                  <TableCell><StateBadge :state="pulse.status" :label="pulseStatusLabel(pulse.status)" /></TableCell>
                  <TableCell class="text-right tabular-nums">{{ formatDuration(pulse.duration) }}</TableCell>
                  <TableCell class="max-w-64 truncate text-sm text-muted-foreground">
                    <span v-if="pulse.turns !== null">{{ t("pulsars.turns", { n: pulse.turns }, pulse.turns) }}</span>
                    <span v-if="failureDetail(pulse)"> {{ failureDetail(pulse) }}</span>
                    <GitPullRequest v-if="pulse.pull_request" class="inline size-3.5" :aria-label="t('pulsars.pullRequest')" />
                  </TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </FadeScroll>
        </template>
      </CardContent>
    </Card>

    <PulseReportSheet :pulse="opened" @close="opened = null" />
    <ConfirmDialog
      v-model:open="deleting"
      destructive
      :title="t('pulsars.deleteTitle', { name: pulsar.name })"
      :description="t('pulsars.deleteDescription')"
      :confirm="t('common.delete')"
      :busy="busy"
      @confirm="act('pulsar-delete')"
    >
      <template #icon><Trash2 /></template>
    </ConfirmDialog>
  </div>
</template>
