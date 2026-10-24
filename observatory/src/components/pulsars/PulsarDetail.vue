<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, Trash2 } from "@lucide/vue";
import { type PulsarAction, pulsarKey } from "../../../shared/activity";
import type { Pulsar, PulseSummary } from "../../../shared/pulsars";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import PulseDays from "@/components/pulsars/PulseDays.vue";
import PulseReportSheet from "@/components/pulsars/PulseReportSheet.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatDuration } from "@/lib/format";
import { pulseMoment, pulseTone, pullRequestNumber, type PulseTone } from "@/lib/pulse-days";
import { pulseStatusLabel } from "@/lib/pulses";
import { scheduleInWords } from "@/lib/schedule-words";
import { useActionsStore } from "@/stores/actions";

// A Pulsar in the tab Pulsars of its Proto (spec #195, mockup Proto-pulsars): its name, its kind and whether it is
// paused, its actions (Run now, Pause or Resume, Edit, Delete), its facts (Planning in words, command or prompt,
// changes, model, turns, timeout), then its Pulses of the last 90 days, as a frieze of days and as a list, newest
// first, each with its report in a side panel.
const props = defineProps<{
  proto: string;
  pulsar: Pulsar;
  allPaused: boolean;
  /** Its Pulses of the last `days` days, newest first; null while they load. */
  pulses: PulseSummary[] | null;
  /** Why they could not be read; empty when they could. */
  error?: string;
  now: number;
  timeZone: string;
  days: number;
}>();
const emit = defineEmits<{ changed: []; edit: []; deleted: [] }>();
const { t, locale } = useI18n();
const actions = useActionsStore();
const key = computed(() => pulsarKey(props.proto, props.pulsar.name));
const busy = computed(() => actions.running(key.value));
const opened = ref<PulseSummary | null>(null);
const deleting = ref(false);

/** How many Pulses the list shows at first, and adds at each "Show more". */
const PAGE = 8;
const shown = ref(PAGE);
const listed = computed(() => (props.pulses ?? []).slice(0, shown.value));
const remaining = computed(() => Math.max(0, (props.pulses?.length ?? 0) - shown.value));

/** Its facts, in the order of the mockup; the command or prompt across two columns when there is room. */
const facts = computed(() => {
  const pulsar = props.pulsar;
  const list: { key: string; label: string; value: string; title?: string; wide?: boolean }[] = [
    { key: "planning", label: t("pulsars.planning"), value: scheduleInWords(pulsar.schedule) ?? pulsar.schedule, title: pulsar.schedule },
    pulsar.kind === "claude"
      ? { key: "text", label: t("pulsars.prompt"), value: pulsar.prompt ?? "", wide: true }
      : { key: "text", label: t("pulsars.command"), value: pulsar.command ?? "", wide: true },
    { key: "changes", label: t("pulsars.changes"), value: pulsar.modify ? t("pulsars.changesModify", { name: pulsar.name }) : t("pulsars.changesNone") },
  ];
  if (pulsar.kind === "claude") {
    list.push({ key: "model", label: t("pulsars.model"), value: pulsar.model ?? "default" });
    list.push({ key: "turns", label: t("pulsars.maxTurns"), value: String(pulsar.max_turns ?? "") });
  }
  list.push({ key: "timeout", label: t("pulsars.timeout"), value: t("common.minutes", { n: pulsar.timeout }) });
  return list;
});

async function act(action: PulsarAction) {
  if (!(await actions.runOnPulsar(props.proto, props.pulsar.name, action))) return;
  if (action === "pulsar-delete") {
    deleting.value = false;
    emit("deleted");
    return;
  }
  emit("changed");
}

/** When a Pulse started, in words: "Today 03:00", "Tue 03:00", "Mon 20 Oct 06:00". */
function when(pulse: PulseSummary): string {
  const at = Date.parse(pulse.started);
  if (Number.isNaN(at)) return pulse.started;
  const moment = pulseMoment(at, props.now, props.timeZone, locale.value);
  return moment.relative ? t(`pulsars.${moment.relative}`, { time: moment.time }) : t("pulsars.at", { date: moment.date, time: moment.time });
}

/** What a Pulse took: "42 s · exit 0", "6 min 3 s · 14 turns"; a dash for a skipped one. */
function meta(pulse: PulseSummary): string {
  if (pulse.status === "skipped") return "—";
  const parts = [formatDuration(pulse.duration)];
  if (pulse.turns !== null) parts.push(t("pulsars.turns", { n: pulse.turns }, pulse.turns));
  else if (pulse.exit_code !== null) parts.push(t("pulsars.exitShort", { code: pulse.exit_code }));
  return parts.join(" · ");
}

/** What a Pulse gave, in words: its status, the reason of a skip. */
function result(pulse: PulseSummary): string {
  if (pulse.status === "skipped" && pulse.reason) return t("pulsars.skippedBecause", { reason: pulse.reason });
  return pulseStatusLabel(pulse.status);
}

/** The square before a Pulse, and the colour of its result. */
const DOT: Record<PulseTone, string> = { ok: "bg-sky-3", quota: "bg-warn", bad: "bg-bad", skipped: "bg-sky-empty" };
const RESULT: Record<PulseTone, string> = { ok: "text-mute", quota: "text-warn", bad: "text-bad", skipped: "text-mute" };

watch(
  () => props.pulsar.name,
  () => {
    opened.value = null;
    shown.value = PAGE;
  },
);
</script>

<template>
  <section class="flex min-w-0 flex-col gap-3.5" aria-labelledby="pulsar-name">
    <div class="flex flex-wrap items-center gap-2.5">
      <h2 id="pulsar-name" class="m-0 font-display text-2xl leading-none font-semibold tracking-[-0.02em] break-all">{{ pulsar.name }}</h2>
      <Badge variant="highlight">{{ t(`pulsars.kinds.${pulsar.kind}`) }}</Badge>
      <Badge v-if="!pulsar.enabled" variant="warn">{{ t("pulsars.paused") }}</Badge>
      <div class="flex flex-wrap items-center gap-2 md:ml-auto">
        <LoaderCircle v-if="busy" class="size-4 animate-spin text-mute" aria-hidden="true" />
        <Button class="max-md:h-11" :disabled="busy" @click="act('pulsar-run')">{{ t("pulsars.runNow") }}</Button>
        <Button v-if="pulsar.enabled" variant="outline" class="max-md:h-11" :disabled="busy" @click="act('pulsar-pause')">{{ t("pulsars.pause") }}</Button>
        <Button v-else variant="outline" class="max-md:h-11" :disabled="busy" @click="act('pulsar-resume')">{{ t("pulsars.resume") }}</Button>
        <Button variant="outline" class="max-md:h-11" :disabled="busy" @click="emit('edit')">{{ t("pulsars.edit") }}</Button>
        <Button
          variant="ghost"
          size="icon"
          class="max-md:size-11"
          :disabled="busy"
          :aria-label="t('pulsars.deleteTitle', { name: pulsar.name })"
          :title="t('pulsars.deleteTitle', { name: pulsar.name })"
          @click="deleting = true"
        >
          <Trash2 aria-hidden="true" />
        </Button>
      </div>
    </div>

    <dl class="m-0 grid grid-cols-[repeat(auto-fill,minmax(180px,1fr))] border-y border-line">
      <div v-for="fact in facts" :key="fact.key" class="flex min-w-0 flex-col gap-2 py-3.5 pr-4" :class="{ 'sm:col-span-2': fact.wide }">
        <dt class="eq-label">{{ fact.label }}</dt>
        <dd class="m-0 text-sm leading-snug break-words" :class="{ 'line-clamp-4': fact.wide }" :title="fact.title ?? (fact.wide ? fact.value : undefined)">
          {{ fact.value }}
        </dd>
      </div>
    </dl>
    <p v-if="allPaused" class="m-0 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute" role="status">{{ t("pulsars.pausedNote") }}</p>

    <p v-if="error" class="m-0 text-sm text-bad" role="alert">{{ error }}</p>
    <template v-else-if="pulses !== null">
      <PulseDays :pulses="pulses" :name="pulsar.name" :now="now" :time-zone="timeZone" :days="days" />
      <p v-if="pulses.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">{{ t("pulsars.noPulses") }}</p>
      <ul v-else class="m-0 list-none border-b border-line p-0" :aria-label="t('pulsars.pulses')">
        <li v-for="pulse in listed" :key="pulse.id" class="flex min-h-13 flex-wrap items-center gap-x-3.5 gap-y-1 border-t border-line py-2">
          <span class="size-2 shrink-0" :class="DOT[pulseTone(pulse.status)]" aria-hidden="true" />
          <time :datetime="pulse.started" class="min-w-32 text-sm">{{ when(pulse) }}</time>
          <span class="eq-mono text-faint tabular-nums">{{ meta(pulse) }}</span>
          <span class="ml-auto flex items-center gap-3.5">
            <a
              v-if="pulse.pull_request"
              :href="pulse.pull_request"
              target="_blank"
              rel="noopener noreferrer"
              class="text-sm text-link"
            >{{ pullRequestNumber(pulse.pull_request) === null ? t("pulsars.pullRequest") : t("pulsars.draftPrNumber", { n: pullRequestNumber(pulse.pull_request)! }) }} ↗</a>
            <span v-else class="text-sm" :class="RESULT[pulseTone(pulse.status)]">{{ result(pulse) }}</span>
            <Button variant="outline" size="sm" class="h-8 max-md:h-11" :aria-label="t('pulsars.reportOf', { when: when(pulse) })" @click="opened = pulse">
              {{ t("pulsars.reportButton") }}
            </Button>
          </span>
        </li>
      </ul>
      <Button v-if="remaining > 0" variant="secondary" class="self-start max-md:h-11" @click="shown += PAGE * 2">
        {{ t("pulsars.more", { n: Math.min(remaining, PAGE * 2) }) }}
      </Button>
    </template>
    <div v-else class="h-40 animate-pulse rounded-xl bg-raise-2" aria-hidden="true" />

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
  </section>
</template>
