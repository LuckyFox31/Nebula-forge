<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { PulseSummary } from "../../../shared/pulsars";
import { pulseDays, toneCounts, type PulseTone } from "@/lib/pulse-days";

// The Pulses of a Pulsar over the last 90 days (spec #195, mockup Proto-pulsars): a square per day of the
// server, the oldest on the left, coloured by what its Pulses gave (passed in the sky, the quota of Claude
// in warn, a failure in bad), empty when none ran. One picture for readers, its counts in words; each
// square names its day and its Pulses on hover. Each Pulse, with its report, is in the list under it.
const props = defineProps<{
  /** The Pulses of the Pulsar, newest first. */
  pulses: PulseSummary[];
  /** Its name, for readers. */
  name: string;
  now: number;
  timeZone: string;
  days: number;
}>();
const { t, locale } = useI18n();

const cells = computed(() => pulseDays(props.pulses, props.now, props.timeZone, props.days));

/** The fill of a square, by the tone of its day. */
const FILL: Record<PulseTone, string> = { ok: "bg-sky-3", quota: "bg-warn", bad: "bg-bad", skipped: "bg-sky-empty" };

const label = computed(() => {
  const counts = toneCounts(props.pulses);
  const said = (["ok", "quota", "bad", "skipped"] as const).filter((tone) => counts[tone] > 0).map((tone) => t(`pulsars.counts.${tone}`, { n: counts[tone] }, counts[tone]));
  return said.length === 0
    ? t("pulsars.friezeNone", { name: props.name, days: props.days })
    : t("pulsars.frieze", { name: props.name, days: props.days, counts: said.join(", ") });
});

/** The day of a square in words, for its hover: "Fri 23 Oct · 2". */
function title(day: string, count: number) {
  const date = new Date(`${day}T12:00:00Z`).toLocaleDateString(locale.value, { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" });
  return count > 0 ? `${date} · ${count}` : date;
}
</script>

<template>
  <div class="flex flex-col gap-3">
    <div class="flex flex-wrap items-baseline gap-3">
      <span class="eq-label">{{ t("pulsars.lastDays", { days }) }}</span>
      <span class="ml-auto flex gap-3 font-mono text-[11px] leading-none font-medium text-faint" aria-hidden="true">
        <span class="flex items-center gap-1.5"><span class="inline-block size-2.25 bg-sky-3" />{{ t("pulsars.legend.ok") }}</span>
        <span class="flex items-center gap-1.5"><span class="inline-block size-2.25 bg-warn" />{{ t("pulsars.legend.quota") }}</span>
        <span class="flex items-center gap-1.5"><span class="inline-block size-2.25 bg-bad" />{{ t("pulsars.legend.failed") }}</span>
      </span>
    </div>
    <div class="flex flex-wrap gap-0.75" role="img" :aria-label="label">
      <span
        v-for="cell in cells"
        :key="cell.day"
        class="size-2.5 md:size-3"
        :class="cell.tone ? FILL[cell.tone] : 'bg-sky-empty'"
        :title="title(cell.day, cell.count)"
      />
    </div>
  </div>
</template>
