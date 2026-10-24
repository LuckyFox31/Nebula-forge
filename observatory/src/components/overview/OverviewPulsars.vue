<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ALL_PULSARS } from "../../../shared/activity";
import type { PulsarsOverview, PulseStatus, PulseSummary, RecentPulsar } from "../../../shared/pulsars";
import { SectionHeader } from "@/components/equinox";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { currentLocale } from "@/i18n";
import { formatClock, formatSpan } from "@/lib/format";
import { nextPulse } from "@/lib/sky";
import { useActionsStore } from "@/stores/actions";

// The Pulsars of every Proto on the overview: whether they run or are all paused, the switch that pauses
// or resumes them all, and the next ones, each with when it runs and its last twelve Pulses in squares
// (passed, failed, stopped by the quota of Claude, skipped). On a phone, a card of the next Pulse. The
// Pulsars come from the sky (GET /api/pulsars), read once a minute and after each action on them.
const props = withDefaults(defineProps<{ pulsars: PulsarsOverview | null; error?: string; now: number; index?: number }>(), {
  error: "",
  index: 3,
});
const { t } = useI18n();
const actions = useActionsStore();

/** How many Pulsars the overview lists, and how many Pulses each strip shows. */
const SHOWN = 4;
const STRIP = 12;

const list = computed(() => props.pulsars?.pulsars ?? []);
/** The next ones first; those that never run again (paused, or no next time) after them. */
const sorted = computed(() =>
  [...list.value].sort((a, b) => (a.next ? Date.parse(a.next) : Infinity) - (b.next ? Date.parse(b.next) : Infinity) || a.name.localeCompare(b.name)),
);
const next = computed(() => nextPulse(props.pulsars));
const nextPulsar = computed(() => (next.value ? list.value.find((pulsar) => pulsar.proto === next.value!.proto && pulsar.name === next.value!.pulsar) : undefined));
const paused = computed(() => props.pulsars?.paused ?? false);
const busy = computed(() => actions.running(ALL_PULSARS));

function toggle() {
  void actions.runOnAllPulsars(paused.value ? "pulsars-resume-all" : "pulsars-pause-all");
}

/** When a Pulsar next runs: in how long within the hour, the time today, else the day and the time. */
function when(pulsar: RecentPulsar) {
  if (!pulsar.next) return pulsar.enabled ? "—" : t("pulsars.paused");
  const at = Date.parse(pulsar.next);
  if (at - props.now < 60 * 60_000) return t("overview.pulsars.in", { when: formatSpan(Math.max(60, (at - props.now) / 1000), "short") });
  if (new Date(at).toDateString() === new Date(props.now).toDateString()) return formatClock(at);
  return `${new Date(at).toLocaleDateString(currentLocale(), { weekday: "short" })} ${formatClock(at)}`;
}

/** The colour of a Pulse in a strip: passed in the sky, failed in bad, the quota in warn, skipped empty. */
const CELL: Record<PulseStatus, string> = {
  success: "bg-sky-3",
  failure: "bg-bad",
  timeout: "bg-bad",
  quota: "bg-warn",
  skipped: "bg-sky-empty",
};

/** The last Pulses of a Pulsar, the oldest on the left. */
function strip(pulsar: RecentPulsar): PulseSummary[] {
  return pulsar.recent.slice(0, STRIP).reverse();
}

/** What a strip shows, for readers: "Last 12 Pulses: 11 succeeded, 1 skipped". */
function stripLabel(pulsar: RecentPulsar) {
  const pulses = strip(pulsar);
  if (pulses.length === 0) return t("pulsars.noPulse");
  const counts = (["success", "failure", "timeout", "quota", "skipped"] as const)
    .map((status) => ({ status, n: pulses.filter((pulse) => pulse.status === status).length }))
    .filter(({ n }) => n > 0)
    .map(({ status, n }) => t(`overview.pulsars.counts.${status}`, { n }, n));
  return t("overview.pulsars.strip", { n: pulses.length, counts: counts.join(", ") }, pulses.length);
}
</script>

<template>
  <section aria-labelledby="overview-pulsars" class="flex flex-col gap-3 md:gap-4">
    <SectionHeader :index="props.index" id="overview-pulsars" :title="t('pulsars.title')">
      <template v-if="props.pulsars && list.length > 0" #meta>
        <span class="text-[11px] tracking-[0.08em] uppercase" :class="paused ? 'text-warn' : 'text-ok'">
          <span aria-hidden="true">● </span>{{ paused ? t("overview.pulsars.paused") : t("overview.pulsars.active") }}
        </span>
      </template>
      <template v-if="props.pulsars && list.length > 0" #action>
        <Button variant="outline" class="hidden md:inline-flex" :disabled="busy" @click="toggle">
          {{ paused ? t("overview.pulsars.resumeAll") : t("overview.pulsars.pauseAll") }}
        </Button>
      </template>
    </SectionHeader>

    <p v-if="props.error && !props.pulsars" class="text-sm text-bad" role="alert">{{ props.error }}</p>
    <div v-else-if="!props.pulsars" class="grid gap-3">
      <Skeleton v-for="row in 2" :key="row" class="h-12 w-full" />
    </div>
    <p v-else-if="list.length === 0" class="m-0 border-y border-line py-4 text-[15px] text-mute">{{ t("overview.pulsars.none") }}</p>

    <template v-else>
      <!-- A computer: the next Pulsars, each with its strip. -->
      <ul role="list" class="m-0 hidden list-none border-b border-line p-0 md:block">
        <li v-for="pulsar in sorted.slice(0, SHOWN)" :key="`${pulsar.proto}.${pulsar.name}`" class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2 border-t border-line py-3.5">
          <RouterLink
            :to="{ name: 'pulsar', params: { name: pulsar.proto, pulsar: pulsar.name } }"
            class="min-w-0 truncate text-[15px] text-ink no-underline hover:underline"
          >
            <b class="font-semibold">{{ pulsar.name }}</b>
            <span class="text-mute"> · {{ pulsar.proto }}<template v-if="pulsar.kind === 'claude'"> · {{ t("pulsars.kinds.claude") }}</template></span>
          </RouterLink>
          <span class="eq-mono text-xs">{{ when(pulsar) }}</span>
          <span class="col-span-2 flex gap-[3px]" role="img" :aria-label="stripLabel(pulsar)">
            <span v-for="pulse in strip(pulsar)" :key="pulse.id" class="size-2.5" :class="CELL[pulse.status] ?? 'bg-sky-empty'" />
            <span v-for="cell in Math.max(0, STRIP - strip(pulsar).length)" :key="`empty-${cell}`" class="size-2.5 bg-sky-empty opacity-50" />
          </span>
        </li>
      </ul>

      <!-- A phone: the next Pulse in a card, its strip, and the switch. -->
      <div class="flex flex-col gap-3 rounded-[18px] bg-raise p-[18px] shadow-[inset_0_0_0_1px_var(--line)] md:hidden">
        <p class="m-0 text-sm text-mute">
          <template v-if="next">
            {{ t("overview.pulsars.nextLead") }}
            <b class="font-semibold text-ink">{{ next.pulsar }}</b>
            {{ t("overview.pulsars.nextOn", { proto: next.proto, when: nextPulsar ? when(nextPulsar) : "" }) }}
          </template>
          <template v-else>{{ paused ? t("headline.onHold.fact") : t("overview.figures.none") }}</template>
        </p>
        <span v-if="nextPulsar && strip(nextPulsar).length > 0" class="flex gap-[3px]" role="img" :aria-label="stripLabel(nextPulsar)">
          <span v-for="pulse in strip(nextPulsar)" :key="pulse.id" class="h-2.5 flex-1" :class="CELL[pulse.status] ?? 'bg-sky-empty'" />
        </span>
        <div class="grid grid-cols-2 gap-2">
          <Button v-if="next" as-child variant="outline" class="h-11">
            <RouterLink :to="{ name: 'proto-pulsars', params: { name: next.proto } }">{{ t("overview.pulsars.ofProto", { proto: next.proto }) }}</RouterLink>
          </Button>
          <Button variant="outline" class="h-11" :class="next ? '' : 'col-span-2'" :disabled="busy" @click="toggle">
            {{ paused ? t("overview.pulsars.resumeAll") : t("overview.pulsars.pauseAll") }}
          </Button>
        </div>
      </div>
    </template>
  </section>
</template>
