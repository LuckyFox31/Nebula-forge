<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { Sample } from "../../../shared/metrics";
import { formatBytes, formatPercent } from "@/lib/format";
import { HEAVY_AT, STORM_AT } from "@/lib/sky";

// The band of the sky on the overview: a cell per metric of the server, its value now and what it is
// of. The same sample as the headline, live.
//
// #202 fills it: the twelve bars of the last 12 hours on top of each cell (height the average of the
// hour, colour its maximum), a cell for the Pulses, the cells as tabs, and the 24-hour matrix of the
// chosen one under the band. Until then, the values alone.
const props = defineProps<{ sample: Sample | null }>();
const { t } = useI18n();

/** The colour of a value: warn from HEAVY_AT, bad from STORM_AT, as the headline reads them. */
function tone(share: number | null) {
  if (share === null) return "";
  return share >= STORM_AT ? "text-bad" : share >= HEAVY_AT ? "text-warn" : "";
}

const cells = computed(() => {
  const server = props.sample?.server;
  const share = (used: number, total: number) => (total > 0 ? used / total : 0);
  return [
    {
      id: "cpu",
      label: t("kpi.cpu"),
      value: server ? formatPercent(server.cpu) : "—",
      caption: t("kpi.cpuDetail"),
      share: server ? server.cpu : null,
    },
    {
      id: "memory",
      label: t("kpi.memory"),
      value: server ? formatBytes(server.memoryUsed) : "—",
      caption: server ? t("overview.sky.of", { total: formatBytes(server.memoryTotal), share: formatPercent(share(server.memoryUsed, server.memoryTotal)) }) : "",
      share: server ? share(server.memoryUsed, server.memoryTotal) : null,
    },
    {
      id: "disk",
      label: t("kpi.disk"),
      value: server ? formatBytes(server.diskUsed) : "—",
      caption: server ? t("overview.sky.of", { total: formatBytes(server.diskTotal), share: formatPercent(share(server.diskUsed, server.diskTotal)) }) : "",
      share: server ? share(server.diskUsed, server.diskTotal) : null,
    },
    {
      id: "network",
      label: t("kpi.network"),
      value: server ? t("overview.sky.rate", { size: formatBytes(server.networkReceived) }) : "—",
      caption: server ? t("overview.sky.network", { sent: t("overview.sky.rate", { size: formatBytes(server.networkSent) }) }) : "",
      // The network has no ceiling: never coloured.
      share: null,
    },
  ];
});
</script>

<template>
  <section id="sky" aria-labelledby="sky-band" class="flex flex-col">
    <div class="flex flex-wrap items-baseline gap-4 pb-3 md:pb-4">
      <h2 id="sky-band" class="eq-label m-0">{{ t("overview.sky.title") }}</h2>
    </div>
    <div class="grid grid-cols-2 border-y border-line md:grid-cols-4">
      <div
        v-for="(cell, index) in cells"
        :key="cell.id"
        class="flex min-w-0 flex-col gap-2 border-line px-0 py-4 md:gap-3 md:border-l md:px-5 md:pb-5 md:first:border-l-0 md:first:pl-0"
        :class="[index % 2 === 1 ? 'max-md:border-l max-md:pl-4' : '', index >= 2 ? 'max-md:border-t' : '']"
      >
        <span class="eq-label">{{ cell.label }}</span>
        <span class="font-display text-2xl leading-none font-semibold tracking-[-0.03em] tabular-nums md:text-4xl" :class="tone(cell.share)">{{ cell.value }}</span>
        <span class="truncate text-[13px] text-faint">{{ cell.caption }}</span>
      </div>
    </div>
  </section>
</template>
