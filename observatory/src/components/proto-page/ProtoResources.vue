<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { Proto } from "../../../shared/protos";
import MonoLabel from "@/components/equinox/MonoLabel.vue";
import SkyBars from "@/components/equinox/SkyBars.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import { formatBytes, formatClock, formatPercent, formatShare } from "@/lib/format";
import { useMetricsHistory } from "@/lib/history-feed";
import { emptyBars, peakBar, protoBars, type Bar } from "@/lib/sky-bars";
import { useMetricsStore } from "@/stores/metrics";

// What a Proto uses (spec #195, mockup Proto, Overview): its CPU and its memory over the last 24 hours,
// one bar an hour (the height its average, the colour its maximum, lib/sky-bars.ts), with what it uses
// now, the share of its ceiling, and its peak of the 24 hours with its time, read from the maximum of
// each hour the API keeps (a brief peak counts even when the hour stays low on average). Its enclosure
// and its containers together, as the CLI samples them once a minute.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const metrics = useMetricsStore();
const history = useMetricsHistory("24h", "1h");
/** The bars of a range not read yet: 24 hours without data. */
const HOUR = 60 * 60 * 1000;
const placeholder = () => emptyBars(Date.now() - 23 * HOUR, HOUR, 24);

const limit = computed(() => props.proto.memory?.limit ?? null);
const cpuBars = computed<Bar[]>(() => (history.data.value ? protoBars(history.data.value, props.proto.name, "cpu") : placeholder()));
const memoryBars = computed<Bar[]>(() =>
  history.data.value ? protoBars(history.data.value, props.proto.name, "memory", limit.value) : placeholder(),
);
const cpuPeak = computed(() => peakBar(cpuBars.value));
const memoryPeak = computed(() => peakBar(memoryBars.value));

/** What it uses now: from the last sample, nothing while none of its containers runs. */
const now = computed(() => metrics.protoMetrics(props.proto.name));
/** Its memory now: what the CLI reads of its slice, else the last sample. */
const memoryNow = computed(() => props.proto.memory?.used ?? now.value?.memory ?? null);

const cpuFact = computed(() =>
  cpuPeak.value
    ? t("proto.overview.cpuPeak", { peak: formatPercent(cpuPeak.value.peak!), time: formatClock(cpuPeak.value.at) })
    : t("proto.overview.cpuQuiet"),
);
const memoryFact = computed(() => {
  const peak = memoryPeak.value ? t("proto.overview.peak", { peak: formatBytes(memoryPeak.value.peak!), time: formatClock(memoryPeak.value.at) }) : "";
  if (!limit.value) return peak;
  const ceiling = t("proto.overview.ofCeiling", { share: formatShare(memoryNow.value ?? 0, limit.value), limit: formatBytes(limit.value) });
  return peak ? `${ceiling} · ${peak}` : ceiling;
});
</script>

<template>
  <TabSection id="proto-resources" :title="t('proto.resources')">
    <template #meta>{{ t("proto.overview.resourcesMeta") }}</template>
    <p v-if="history.error.value" class="m-0 text-sm text-bad" role="alert">{{ history.error.value }}</p>
    <div class="grid grid-cols-1 border-y border-line sm:grid-cols-2">
      <div class="flex min-w-0 flex-col gap-2.5 py-4.5 sm:pr-5">
        <SkyBars class="h-18" :bars="cpuBars" :label="t('proto.overview.cpuBars', { name: proto.name })" stress-last />
        <MonoLabel>{{ t("kpi.cpu") }}</MonoLabel>
        <p class="m-0 font-display text-[32px] leading-none font-semibold tracking-[-0.03em]">
          <template v-if="now">
            {{ formatPercent(now.cpu) }}<span class="ml-1.5 text-[15px] font-medium tracking-normal text-faint">{{ t("proto.overview.ofServer") }} · {{ cpuFact }}</span>
          </template>
          <template v-else>
            {{ t("proto.overview.idle") }}<span class="ml-1.5 text-[15px] font-medium tracking-normal text-faint">· {{ cpuFact }}</span>
          </template>
        </p>
      </div>
      <div class="flex min-w-0 flex-col gap-2.5 border-line py-4.5 max-sm:border-t sm:border-l sm:pl-5">
        <SkyBars class="h-18" :bars="memoryBars" :label="t('proto.overview.memoryBars', { name: proto.name })" stress-last />
        <MonoLabel>{{ t("kpi.memory") }}</MonoLabel>
        <p class="m-0 font-display text-[32px] leading-none font-semibold tracking-[-0.03em]">
          <template v-if="memoryNow !== null">{{ formatBytes(memoryNow) }}</template>
          <template v-else>{{ t("proto.overview.idle") }}</template>
          <span v-if="memoryFact" class="ml-1.5 text-[15px] font-medium tracking-normal text-faint">{{ memoryFact }}</span>
        </p>
      </div>
    </div>
  </TabSection>
</template>
