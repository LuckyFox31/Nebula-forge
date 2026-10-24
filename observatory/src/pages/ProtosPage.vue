<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { Search } from "@lucide/vue";
import { NEAR_MEMORY_LIMIT, type Proto } from "../../shared/protos";
import { CellGauge, MonoLabel, SkyBars } from "@/components/equinox";
import NebulaMark from "@/components/brand/NebulaMark.vue";
import NewProtoDialog from "@/components/overview/NewProtoDialog.vue";
import ProtoAvatar from "@/components/overview/ProtoAvatar.vue";
import ProtoRowMenu from "@/components/protos/ProtoRowMenu.vue";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { formatBytes, formatClock, formatPercent } from "@/lib/format";
import { useMetricsHistory } from "@/lib/history-feed";
import { PROTO_FILTERS, listedProtos, protoFilterCounts, protoState, sessionTone, type ProtoFilter, type ProtoListState } from "@/lib/proto-list";
import { emptyBars, peakBar, protoBars, type Bar } from "@/lib/sky-bars";
import { useMetricsStore } from "@/stores/metrics";
import { useProtosStore } from "@/stores/protos";

// The page Protos of Equinox (spec #195, ticket #203): a headline of how many Protos there are and how many run, the
// filters by state with their counts (lib/proto-list.ts), then every Proto with its state, its services, its Previews,
// its CPU over the last 12 hours (one bar an hour: its height the average, its colour the maximum, lib/sky-bars.ts), its
// memory against its ceiling (the peak of the 12 hours told to readers), its Claude session, and the menu of its actions.
// A table from a wide screen on (scrolled in its frame when narrow), stacked cards on a phone and a tablet.
const { t } = useI18n();
const protos = useProtosStore();
const metrics = useMetricsStore();
const history = useMetricsHistory("12h", "1h");
const query = ref("");
const filter = ref<ProtoFilter>("all");

const all = computed(() => protos.protos ?? []);
const counts = computed(() => protoFilterCounts(all.value));
const rows = computed(() => listedProtos(all.value, filter.value, query.value));

/** The periods of 12 hours, an hour each: the number of bars of a row, and the hour of an empty one. */
const HOURS = 12;
const HOUR_MS = 3_600_000;

function choose(value: unknown) {
  // A segment pressed again stays on: a filter is always chosen.
  if (typeof value === "string" && (PROTO_FILTERS as readonly string[]).includes(value)) filter.value = value as ProtoFilter;
}

/** The bars of a Proto over 12 hours: its CPU, or its memory against its ceiling; every hour without data until the history is read. */
function barsOf(proto: Proto, metric: "cpu" | "memory"): Bar[] {
  const data = history.data.value;
  if (!data) return emptyBars(Math.floor(Date.now() / HOUR_MS) * HOUR_MS - (HOURS - 1) * HOUR_MS, HOUR_MS, HOURS);
  return protoBars(data, proto.name, metric, proto.memory?.limit);
}

/** What a Proto uses of the CPU now, as the last sample tells; null while none of its containers runs. */
function cpuNow(proto: Proto): number | null {
  return metrics.protoMetrics(proto.name)?.cpu ?? null;
}

/** The description of the CPU bars of a row: now, and the peak of the 12 hours with its hour. */
function cpuLabel(proto: Proto, bars: Bar[]): string {
  const peak = peakBar(bars);
  const now = cpuNow(proto);
  if (!peak) return t("protos.cpuLabelEmpty", { name: proto.name });
  return t("protos.cpuLabel", { name: proto.name, now: now === null ? "—" : formatPercent(now), peak: formatPercent(peak.peak!), time: formatClock(peak.at) });
}

/** The memory of a row, as written: "1.5 GB of 4 GB", what it uses without a ceiling, or that nothing runs. */
function memoryText(proto: Proto): string {
  const memory = proto.memory;
  if (!memory || memory.used === null) return t("protos.nothingRuns");
  if (!memory.limit) return formatBytes(memory.used);
  return t("overview.protos.memoryOf", { used: formatBytes(memory.used), limit: formatBytes(memory.limit) });
}

/**
 * The description of the gauge of the memory: the same figures, with the peak of the 12 hours when the history has one
 * above what it uses now (the history counts its containers, the ceiling its enclosure too: a lower peak would mislead).
 */
function memoryLabel(proto: Proto): string {
  const peak = peakBar(barsOf(proto, "memory"));
  const now = t("protos.memoryLabel", { name: proto.name, memory: memoryText(proto) });
  if (!peak || peak.peak! < (proto.memory?.used ?? 0)) return now;
  return `${now} ${t("protos.memoryPeak", { peak: formatBytes(peak.peak!), time: formatClock(peak.at) })}`;
}

/** Whether the memory of a Proto is near its ceiling (the tone of its figures, as the gauge turns warn from 90 %). */
function memoryNear(proto: Proto): boolean {
  const memory = proto.memory;
  return !!memory?.limit && memory.used !== null && memory.used >= memory.limit * NEAR_MEMORY_LIMIT;
}

function servicesUp(proto: Proto) {
  return proto.services.filter((service) => service.state === "running").length;
}

/** The colour of the figures of the services: warn when it runs in part, muted when stopped. */
function servicesTone(proto: Proto) {
  const state = protoState(proto);
  return state === "partial" ? "text-warn" : state === "stopped" ? "text-mute" : state === "unreadable" ? "text-faint" : "text-ink";
}

/** Its session as a row tells it: Live when active, else the state systemd gives, and when it must restart. */
function sessionText(proto: Proto): string {
  const state = proto.session === "active" ? t("overview.protos.live") : t(`session.${proto.session}`, proto.session);
  return proto.restartNeeded ? `${state} · ${t("protos.restartNeeded")}` : state;
}

const SESSION_TONE = { ok: "text-ok", bad: "text-bad", mute: "text-mute" } as const;

function hostOf(url: string) {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

/** The dot of each state. */
const DOT: Record<ProtoListState, string> = {
  running: "bg-ok",
  partial: "bg-warn",
  stopped: "bg-faint",
  unreadable: "bg-bad",
};

/** The columns of the table, as the mockup draws them; the Previews and the session only from a wide screen on. */
const COLUMNS =
  "grid grid-cols-[minmax(180px,1.4fr)_110px_100px_150px_170px_48px] xl:grid-cols-[minmax(200px,1.4fr)_110px_100px_minmax(160px,1.2fr)_150px_170px_120px_48px]";

onMounted(() => protos.listen());
onUnmounted(() => protos.stop());
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-6 md:gap-9">
    <header class="flex flex-wrap items-end gap-5">
      <div class="flex max-w-[760px] flex-col gap-3">
        <MonoLabel>{{ t("nav.protos") }}</MonoLabel>
        <h1 class="m-0 font-display text-[40px] leading-none font-semibold tracking-[-0.035em] md:text-[56px]">
          <template v-if="all.length > 0">
            {{ t("protos.headlineCount", { n: all.length }, all.length) }},
            <span class="text-highlight">{{ t("protos.headlineRunning", { n: counts.running }, counts.running) }}</span>
          </template>
          <template v-else>{{ t("protos.title") }}</template>
        </h1>
        <p class="m-0 text-[15px] leading-normal text-mute">{{ t("protos.description") }}</p>
      </div>
      <label
        class="flex h-11 min-w-0 flex-1 items-center gap-2 rounded-lg px-3 text-mute shadow-[inset_0_0_0_1px_var(--line)] focus-within:outline-2 focus-within:outline-highlight sm:ml-auto sm:h-10 sm:w-60 sm:flex-none"
      >
        <Search class="size-4 shrink-0" aria-hidden="true" />
        <input
          v-model="query"
          type="search"
          :placeholder="t('protos.filter')"
          :aria-label="t('protos.filter')"
          class="min-w-0 flex-1 border-0 bg-transparent text-sm text-ink outline-none placeholder:text-faint"
        />
      </label>
    </header>
    <p v-if="protos.error" class="text-sm text-bad" role="alert">{{ protos.error }}</p>

    <div v-if="protos.protos === null" class="flex flex-col gap-3" role="status" :aria-label="t('protos.loading')">
      <Skeleton v-for="index in 6" :key="index" class="h-14 w-full" />
    </div>
    <div v-else-if="all.length === 0" class="flex flex-col items-center gap-3 border-y border-line py-12 text-center">
      <NebulaMark class="size-16" />
      <p class="m-0 font-display text-lg font-semibold">{{ t("empty.title") }}</p>
      <p class="m-0 max-w-md text-sm text-mute">{{ t("empty.description") }} {{ t("empty.nursery") }}</p>
      <NewProtoDialog variant="outline" />
    </div>

    <template v-else>
      <div class="flex flex-wrap items-center gap-3">
        <ToggleGroup type="single" class="flex-wrap" :model-value="filter" :aria-label="t('protos.show')" @update:model-value="choose">
          <ToggleGroupItem v-for="each in PROTO_FILTERS" :key="each" :value="each" class="min-h-11 sm:min-h-0">
            {{ t(`protos.filters.${each}`) }}
            <span class="font-mono text-[11px] opacity-80">{{ counts[each] }}</span>
          </ToggleGroupItem>
        </ToggleGroup>
        <MonoLabel class="ml-auto hidden lg:inline">{{ t("protos.range") }}</MonoLabel>
      </div>

      <p v-if="rows.length === 0" class="m-0 text-sm text-mute" role="status">{{ t("protos.noMatch") }}</p>

      <template v-else>
        <!-- A wide screen: the table, scrolled in its frame when the window is narrow. -->
        <div class="hidden overflow-x-auto lg:block">
          <div role="table" :aria-label="t('nav.protos')" class="min-w-[760px] border-b border-line">
            <div role="rowgroup">
              <div role="row" :class="COLUMNS">
                <span role="columnheader" class="eq-label pr-3 pb-2.5">{{ t("protos.name") }}</span>
                <span role="columnheader" class="eq-label pr-3 pb-2.5">{{ t("protos.state") }}</span>
                <span role="columnheader" class="eq-label pr-3 pb-2.5">{{ t("protos.services") }}</span>
                <span role="columnheader" class="eq-label hidden pr-3 pb-2.5 xl:block">{{ t("protos.previews") }}</span>
                <span role="columnheader" class="eq-label pr-3 pb-2.5">{{ t("protos.cpu") }}</span>
                <span role="columnheader" class="eq-label pr-3 pb-2.5">{{ t("protos.memory") }}</span>
                <span role="columnheader" class="eq-label hidden pr-3 pb-2.5 xl:block">{{ t("protos.session") }}</span>
                <span role="columnheader" class="pb-2.5"><span class="sr-only">{{ t("common.actions") }}</span></span>
              </div>
            </div>
            <div role="rowgroup">
              <div v-for="proto in rows" :key="proto.name" role="row" :class="COLUMNS" class="border-t border-line hover:bg-raise/50">
                <span role="cell" class="flex min-w-0 items-center gap-3 py-3.5 pr-3">
                  <ProtoAvatar :name="proto.name" :stopped="protoState(proto) === 'stopped'" class="size-9 rounded-[10px] text-[15px]" />
                  <span class="flex min-w-0 flex-col items-start gap-[5px]">
                    <RouterLink
                      :to="{ name: 'proto', params: { name: proto.name } }"
                      class="max-w-full truncate font-display text-[17px] leading-none font-semibold text-ink no-underline hover:underline"
                      :title="proto.name"
                    >
                      {{ proto.name }}
                    </RouterLink>
                    <Badge v-if="proto.privileged" variant="warn" :title="t('privileged.badgeHint')">{{ t("privileged.badge") }}</Badge>
                    <Badge v-else-if="proto.privileged_request" variant="highlight" :title="t('privileged.requestHint')">{{ t("protos.request") }}</Badge>
                  </span>
                </span>
                <span role="cell" class="flex items-center gap-2 py-3.5 pr-3 text-sm" :class="protoState(proto) === 'stopped' ? 'text-mute' : 'text-ink'">
                  <span class="size-2 shrink-0 rounded-full" :class="DOT[protoState(proto)]" aria-hidden="true" />
                  {{ t(`status.${protoState(proto)}`) }}
                </span>
                <span role="cell" class="flex items-center py-3.5 pr-3 eq-mono tabular-nums" :class="servicesTone(proto)">
                  <template v-if="proto.error">—</template>
                  <template v-else>
                    <span class="sr-only">{{ t("protos.servicesRunning", { running: servicesUp(proto), n: proto.services.length }) }}</span>
                    <span aria-hidden="true">{{ servicesUp(proto) }} / {{ proto.services.length }}</span>
                  </template>
                </span>
                <span role="cell" class="hidden min-w-0 items-center gap-2 py-3.5 pr-3 xl:flex">
                  <template v-if="proto.previews.length">
                    <a
                      :href="proto.previews[0]!.url"
                      target="_blank"
                      rel="noopener"
                      class="min-w-0 truncate eq-mono text-link"
                      :aria-label="t('overview.protos.openPreview', { host: hostOf(proto.previews[0]!.url) })"
                    >
                      {{ hostOf(proto.previews[0]!.url) }} ↗
                    </a>
                    <span v-if="proto.previews.length > 1" class="shrink-0 font-mono text-xs text-faint" :title="proto.previews.slice(1).map((preview) => hostOf(preview.url)).join(', ')">
                      {{ t("protos.morePreviews", { n: proto.previews.length - 1 }) }}
                    </span>
                  </template>
                  <span v-else class="eq-mono text-faint">{{ t("protos.noPreview") }}</span>
                </span>
                <span role="cell" class="flex items-center gap-2.5 py-3.5 pr-3">
                  <SkyBars :bars="barsOf(proto, 'cpu')" :label="cpuLabel(proto, barsOf(proto, 'cpu'))" class="h-6 w-16 shrink-0" />
                  <span class="eq-mono tabular-nums" aria-hidden="true">{{ cpuNow(proto) === null ? "—" : formatPercent(cpuNow(proto)!) }}</span>
                </span>
                <span role="cell" class="flex flex-col items-start justify-center gap-1.5 py-3.5 pr-3">
                  <CellGauge
                    v-if="proto.memory?.limit && proto.memory.used !== null"
                    :value="proto.memory.used"
                    :max="proto.memory.limit"
                    :tone="proto.memory.oom_kills > 0 ? 'bad' : undefined"
                    :label="memoryLabel(proto)"
                  />
                  <CellGauge v-else :value="0" :max="1" :label="memoryLabel(proto)" />
                  <span class="font-mono text-xs leading-none font-medium" :class="memoryNear(proto) ? 'text-warn' : 'text-faint'" aria-hidden="true">
                    {{ memoryText(proto) }}
                  </span>
                </span>
                <span role="cell" class="hidden items-center py-3.5 pr-3 text-sm xl:flex" :class="SESSION_TONE[sessionTone(proto.session)]">
                  {{ sessionText(proto) }}
                </span>
                <span role="cell" class="flex items-center justify-end py-2">
                  <ProtoRowMenu :proto="proto" />
                </span>
              </div>
            </div>
          </div>
        </div>

        <!-- A phone or a tablet: stacked cards, each leading to its Proto, its menu beside its state. -->
        <ul role="list" class="m-0 flex list-none flex-col gap-2.5 p-0 lg:hidden">
          <li
            v-for="proto in rows"
            :key="proto.name"
            class="relative flex flex-col gap-3 rounded-[18px] bg-raise p-4 shadow-[inset_0_0_0_1px_var(--line)]"
          >
            <span class="flex items-center gap-3">
              <ProtoAvatar :name="proto.name" :stopped="protoState(proto) === 'stopped'" class="size-10 rounded-lg text-[15px]" />
              <span class="min-w-0 flex-1">
                <span class="flex min-w-0 items-center gap-2">
                  <RouterLink
                    :to="{ name: 'proto', params: { name: proto.name } }"
                    class="truncate font-display text-[17px] leading-tight font-semibold text-ink no-underline after:absolute after:inset-0 after:rounded-[18px]"
                  >
                    {{ proto.name }}
                  </RouterLink>
                  <Badge v-if="proto.privileged" variant="warn">{{ t("privileged.badge") }}</Badge>
                  <Badge v-else-if="proto.privileged_request" variant="highlight">{{ t("protos.request") }}</Badge>
                </span>
                <span class="block truncate text-[13px]" :class="servicesTone(proto)">
                  {{ proto.error ? t("protoRow.unreadable") : t("protos.servicesCard", { running: servicesUp(proto), n: proto.services.length }, proto.services.length) }}
                  · <span :class="SESSION_TONE[sessionTone(proto.session)]">{{ sessionText(proto) }}</span>
                </span>
              </span>
              <span class="inline-flex shrink-0 items-center gap-1.5 text-[13px]" :class="protoState(proto) === 'stopped' ? 'text-mute' : 'text-ink'">
                <span class="size-2 rounded-full" :class="DOT[protoState(proto)]" aria-hidden="true" />
                <span class="max-sm:sr-only">{{ t(`status.${protoState(proto)}`) }}</span>
              </span>
              <ProtoRowMenu :proto="proto" />
            </span>
            <span class="flex items-center gap-3">
              <SkyBars :bars="barsOf(proto, 'cpu')" :label="cpuLabel(proto, barsOf(proto, 'cpu'))" class="h-6 w-24 shrink-0" />
              <span class="font-mono text-xs leading-none font-medium text-mute" aria-hidden="true">
                {{ t("protos.cpu") }} {{ cpuNow(proto) === null ? "—" : formatPercent(cpuNow(proto)!) }}
              </span>
              <span class="ml-auto truncate font-mono text-xs leading-none font-medium" :class="memoryNear(proto) ? 'text-warn' : 'text-faint'">
                <span class="sr-only">{{ memoryLabel(proto) }}</span>
                <span aria-hidden="true">{{ memoryText(proto) }}</span>
              </span>
            </span>
          </li>
        </ul>
      </template>
    </template>
  </div>
</template>
