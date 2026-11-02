<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ChevronRight } from "@lucide/vue";
import { firstSlot, HISTORY_RANGES, HISTORY_STEPS, type History, type HistoryRange, type HistoryStep, type Sample } from "../../../shared/metrics";
import type { PulseHistory } from "../../../shared/pulsars";
import { DotMatrix, SkyBars } from "@/components/equinox";
import { formatBytes, formatClock, formatList, formatNumber, formatPercent } from "@/lib/format";
import { useMetricsHistory, usePulseHistory } from "@/lib/history-feed";
import { HEAVY_AT, STORM_AT } from "@/lib/sky";
import {
  type Bar,
  emptyBars,
  missingBars,
  peakBar,
  pulseBars,
  pulseTotals,
  serverBars,
  serverChange,
  SKY_METRICS,
  type SkyMetric,
  tickIndexes,
  toPeak,
  valueSpan,
} from "@/lib/sky-bars";

// The band of the sky on the overview (spec #195, #202): a cell per metric (CPU, memory, disk,
// network, Pulses) with its value now, what it is of, and twelve bars, one per hour of the last 12
// hours: the height the average of the hour against the highest of the twelve, the colour its maximum (a brief peak colours its bar even
// when the average stays low), an hour without a sample hatched. The cells are tabs: the chosen one
// shows its last 24 hours under the band, a matrix of dots every 30 minutes. On a phone, after the
// mockup, the cells are a list whose rows unfold their matrix.
//
// The value now is the sample of the headline (the same snapshot, live); the bars and the matrix come
// from the history by steps (lib/history-feed.ts), read again at each sample, so they follow it too.
// The bars and dots are read by lib/sky-bars.ts.
const props = defineProps<{ sample: Sample | null }>();
const { t } = useI18n();

const hours = useMetricsHistory("12h", "1h");
const halfHours = useMetricsHistory("24h", "30m");
const pulseHours = usePulseHistory("12h", "1h");
const pulseHalfHours = usePulseHistory("24h", "30m");

/** The metric whose 24 hours show under the band, on a computer. */
const selected = ref<SkyMetric>("cpu");
/** The row unfolded on a phone, if any. */
const open = ref<SkyMetric | null>(null);

/** Placeholder bars while a range is read: low, empty, never taken for hours without data. */
function waiting(range: HistoryRange, step: HistoryStep): Bar[] {
  const bucket = HISTORY_STEPS[step];
  return emptyBars(firstSlot(range, step, Date.now()), bucket, HISTORY_RANGES[range] / bucket).map((bar) => ({ ...bar, height: 0, tone: "empty" }));
}

/** The bars of a metric over a range, from its history (or its Pulses); placeholders until it is read. */
function barsOf(metric: SkyMetric, history: History | null, pulses: PulseHistory | null, range: HistoryRange, step: HistoryStep): Bar[] {
  if (metric === "pulses") return pulses ? pulseBars(pulses) : waiting(range, step);
  return history ? serverBars(history, metric) : waiting(range, step);
}

const bars12 = computed(() =>
  Object.fromEntries(SKY_METRICS.map((metric) => [metric, barsOf(metric, hours.data.value, pulseHours.data.value, "12h", "1h")])) as Record<SkyMetric, Bar[]>,
);
const bars24 = computed(() =>
  Object.fromEntries(SKY_METRICS.map((metric) => [metric, barsOf(metric, halfHours.data.value, pulseHalfHours.data.value, "24h", "30m")])) as Record<SkyMetric, Bar[]>,
);
const pulses12 = computed(() => (pulseHours.data.value ? pulseTotals(pulseHours.data.value) : null));

/** A value of the metric as written: a share, or bytes per second for the network. */
function written(metric: SkyMetric, value: number): string {
  return metric === "network" ? t("overview.sky.rate", { size: formatBytes(value) }) : formatPercent(value);
}

/** "peak 55% at 19:00" over the bars, or null without data. */
function peakOf(metric: SkyMetric, bars: Bar[]): string | null {
  const peak = peakBar(bars);
  return peak ? t("overview.sky.peakAt", { value: written(metric, peak.peak!), time: formatClock(peak.at) }) : null;
}

/** The colour of a value now: warn from HEAVY_AT, bad from STORM_AT, as the headline reads them. */
function tone(share: number | null) {
  if (share === null) return "";
  return share >= STORM_AT ? "text-bad" : share >= HEAVY_AT ? "text-warn" : "";
}

/** The Pulsars that failed, by name: "health-check", or their count beyond two. */
function failingNames(failing: { proto: string; pulsar: string }[]): string {
  return failing.length <= 2 ? formatList(failing.map((one) => one.pulsar)) : t("overview.sky.pulsarsCount", { count: failing.length });
}

const share = (used: number, total: number) => (total > 0 ? used / total : 0);

/** What a cell shows: its label, its value now, what it is of, and the colour of its value. */
interface Cell {
  id: SkyMetric;
  label: string;
  value: string;
  caption: string;
  /** The caption of a row of the phone, short enough for its line. */
  short: string;
  tone: string;
  /** The twelve bars, and what they say, for readers. */
  bars: Bar[];
  summary: string;
}

const cells = computed<Cell[]>(() => {
  const server = props.sample?.server;
  const summaryOf = (metric: SkyMetric, main: string | null) => {
    const bars = bars12.value[metric];
    const loaded = metric === "pulses" ? pulseHours.data.value !== null : hours.data.value !== null;
    if (!loaded) return t("overview.sky.noHistory");
    const missing = missingBars(bars);
    const parts = [main ?? t("overview.sky.noHistory")];
    if (missing > 0) parts.push(t("overview.sky.missing", { count: missing }, missing));
    return parts.join("; ");
  };
  const disk = hours.data.value ? serverChange(hours.data.value, "diskUsed") : null;
  const pulses = pulses12.value;
  return [
    {
      id: "cpu",
      label: t("kpi.cpu"),
      value: server ? formatPercent(server.cpu) : "—",
      caption: peakOf("cpu", bars12.value.cpu) ?? t("kpi.cpuDetail"),
      short: t("kpi.cpuDetail"),
      tone: server ? tone(server.cpu) : "text-faint",
      bars: bars12.value.cpu,
      summary: summaryOf("cpu", peakOf("cpu", bars12.value.cpu)),
    },
    {
      id: "memory",
      label: t("kpi.memory"),
      value: server ? formatBytes(server.memoryUsed) : "—",
      caption: server ? t("overview.sky.of", { total: formatBytes(server.memoryTotal), share: formatPercent(share(server.memoryUsed, server.memoryTotal)) }) : "",
      short: server ? t("overview.sky.ofShort", { total: formatBytes(server.memoryTotal) }) : "",
      tone: server ? tone(share(server.memoryUsed, server.memoryTotal)) : "text-faint",
      bars: bars12.value.memory,
      summary: summaryOf("memory", peakOf("memory", bars12.value.memory)),
    },
    {
      id: "disk",
      label: t("kpi.disk"),
      value: server ? formatBytes(server.diskUsed) : "—",
      caption: server
        ? disk !== null
          ? t("overview.sky.diskChange", { total: formatBytes(server.diskTotal), change: signed(disk) })
          : t("overview.sky.of", { total: formatBytes(server.diskTotal), share: formatPercent(share(server.diskUsed, server.diskTotal)) })
        : "",
      short: server ? t("overview.sky.ofShort", { total: formatBytes(server.diskTotal) }) : "",
      tone: server ? tone(share(server.diskUsed, server.diskTotal)) : "text-faint",
      bars: bars12.value.disk,
      summary: summaryOf("disk", peakOf("disk", bars12.value.disk)),
    },
    {
      id: "network",
      label: t("kpi.network"),
      value: server ? t("overview.sky.rate", { size: formatBytes(server.networkReceived) }) : "—",
      caption: server ? t("overview.sky.network", { sent: t("overview.sky.rate", { size: formatBytes(server.networkSent) }) }) : "",
      short: server ? t("overview.sky.networkShort") : "",
      // The network has no ceiling: its value is never coloured.
      tone: server ? "" : "text-faint",
      bars: bars12.value.network,
      summary: summaryOf("network", peakOf("network", bars12.value.network)),
    },
    {
      id: "pulses",
      label: t("overview.sky.pulses"),
      value: pulses ? formatNumber(pulses.ran) : "—",
      caption: !pulses
        ? ""
        : pulses.failed > 0
          ? t("overview.sky.pulsesFailed", { count: formatNumber(pulses.failed), names: failingNames(pulses.failing) })
          : pulses.ran > 0
            ? t("overview.sky.pulsesPassed")
            : t("overview.sky.pulsesNone"),
      short: !pulses
        ? ""
        : pulses.failed > 0
          ? t("overview.sky.pulsesFailedShort", { count: formatNumber(pulses.failed) })
          : t("overview.sky.pulsesPassedShort"),
      tone: !pulses ? "text-faint" : pulses.failed > 0 ? "text-bad" : "",
      bars: bars12.value.pulses,
      summary: pulses ? t("overview.sky.pulsesSummary", { ran: formatNumber(pulses.ran), failed: formatNumber(pulses.failed) }) : t("overview.sky.noHistory"),
    },
  ];
});

/** A change of size with its sign: "+1.1 GB", "−200 MB". */
function signed(bytes: number): string {
  return `${bytes < 0 ? "−" : "+"}${formatBytes(Math.abs(bytes))}`;
}

/** What the 24 hours of a metric say, in a sentence: under the title of the matrix, and to readers. */
function noteOf(metric: SkyMetric): string {
  const bars = bars24.value[metric];
  if (metric === "pulses") return t("overview.sky.notes.pulses");
  const history = halfHours.data.value;
  if (!history || history.server.length === 0) return t("overview.sky.notes.empty");
  const peak = peakBar(bars);
  if (metric === "cpu") return t("overview.sky.notes.peak", { value: formatPercent(peak!.peak!), time: formatClock(peak!.at) });
  if (metric === "network") return t("overview.sky.notes.network", { value: written("network", peak!.peak!), time: formatClock(peak!.at) });
  if (metric === "memory") {
    const span = valueSpan(bars)!;
    return t("overview.sky.notes.span", { low: formatPercent(span.low), high: formatPercent(span.high) });
  }
  const change = serverChange(history, "diskUsed") ?? 0;
  if (Math.abs(change) < 1_000_000) return t("overview.sky.notes.steady");
  return t(change > 0 ? "overview.sky.notes.grew" : "overview.sky.notes.shrank", { size: formatBytes(Math.abs(change)) });
}

/** The description of the matrix of a metric: what it shows and what it says. */
function matrixLabel(cell: Cell): string {
  const missing = cell.id === "pulses" ? 0 : halfHours.data.value ? missingBars(bars24.value[cell.id]) : 0;
  const parts = [noteOf(cell.id)];
  if (missing > 0 && halfHours.data.value?.server.length) parts.push(t("overview.sky.missing", { count: missing }, missing));
  return t("overview.sky.matrixLabel", { metric: cell.label, summary: parts.join(" ") });
}

/** The times under a matrix: the start, each quarter, then now. */
function ticksOf(bars: Bar[]): string[] {
  return [...tickIndexes(bars.length).map((index) => formatClock(bars[index]!.at)), t("overview.sky.now")];
}

const current = computed(() => cells.value.find((cell) => cell.id === selected.value)!);
const error = computed(() => hours.error.value || pulseHours.error.value);

// The tabs of the band move with the arrows, Home and End, as a tab list does.
const tabs = ref<HTMLButtonElement[]>([]);
function onKey(event: KeyboardEvent, index: number) {
  const last = SKY_METRICS.length - 1;
  const to = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: last }[event.key];
  if (to === undefined) return;
  event.preventDefault();
  const target = (to + SKY_METRICS.length) % SKY_METRICS.length;
  selected.value = SKY_METRICS[target]!;
  void nextTick(() => tabs.value[target]?.focus());
}

/** The borders of a cell of the band: three per row up to a large screen, five beyond. */
function cellBorder(index: number): string {
  return [
    index % 3 === 0 ? "max-xl:border-l-0" : "",
    index >= 3 ? "max-xl:border-t" : "",
    index === 0 ? "xl:border-l-0" : "",
  ].join(" ");
}

/** The legend: the four levels of the sky, then near the limit, failed and without data. */
const LEVELS = ["bg-sky-1", "bg-sky-2", "bg-sky-3", "bg-sky-4"];
</script>

<template>
  <section id="sky" aria-labelledby="sky-band" class="flex flex-col">
    <!-- A computer: the band of five tabs, and the matrix of the chosen one under it. -->
    <div class="max-md:hidden">
      <div class="flex flex-wrap items-baseline gap-4 pb-4">
        <h2 id="sky-band" class="eq-label m-0">{{ t("overview.sky.title") }}</h2>
        <span class="ml-auto flex flex-wrap items-center gap-2 font-mono text-[11px] leading-none font-medium text-faint uppercase" aria-hidden="true">
          {{ t("overview.sky.legendLow") }}
          <span v-for="level in LEVELS" :key="level" class="size-3" :class="level" />
          {{ t("overview.sky.legendHigh") }}
          <span class="ml-1.5 size-3 bg-warn" />{{ t("overview.sky.legendNear") }}
          <span class="ml-1.5 size-3 bg-bad" />{{ t("overview.sky.legendFailed") }}
          <span class="sky-hatch ml-1.5 size-3" />{{ t("overview.sky.legendNoData") }}
        </span>
      </div>
      <div class="grid grid-cols-3 border-b border-line xl:grid-cols-5" role="tablist" :aria-label="t('overview.sky.metrics')">
        <button
          v-for="(cell, index) in cells"
          :id="`sky-tab-${cell.id}`"
          :key="cell.id"
          ref="tabs"
          type="button"
          role="tab"
          class="flex min-w-0 cursor-pointer flex-col gap-3 border-l border-line px-5 pb-5 text-left transition-colors outline-none hover:bg-raise focus-visible:ring-2 focus-visible:ring-highlight focus-visible:ring-inset"
          :class="[cellBorder(index), cell.id === selected ? 'bg-select shadow-[inset_0_-3px_0_var(--ink)] hover:bg-select' : '']"
          :aria-selected="cell.id === selected"
          :tabindex="cell.id === selected ? 0 : -1"
          aria-controls="sky-panel"
          :aria-label="`${cell.label} ${cell.value}, ${cell.caption}`"
          :aria-describedby="`sky-bars-${cell.id}`"
          @click="selected = cell.id"
          @keydown="onKey($event, index)"
        >
          <SkyBars :bars="toPeak(cell.bars)" decorative stress-last class="h-24" />
          <span class="eq-label">{{ cell.label }}</span>
          <span class="truncate font-display text-4xl leading-none font-semibold tracking-[-0.03em] tabular-nums" :class="cell.tone">{{ cell.value }}</span>
          <span class="truncate text-[13px] text-faint">{{ cell.caption }}</span>
          <span :id="`sky-bars-${cell.id}`" class="sr-only">{{ t("overview.sky.barsLabel", { metric: cell.label, summary: cell.summary }) }}</span>
        </button>
      </div>
      <div id="sky-panel" role="tabpanel" :aria-labelledby="`sky-tab-${selected}`" class="flex flex-col gap-3.5 pt-6">
        <div class="flex flex-wrap items-baseline gap-3.5">
          <span class="font-display text-xl leading-none font-semibold">{{ t("overview.sky.last24", { metric: current.label }) }}</span>
          <span class="text-[13px] text-mute">{{ noteOf(current.id) }}</span>
          <span class="eq-label ml-auto">{{ t("overview.sky.every30") }}</span>
        </div>
        <DotMatrix :bars="bars24[current.id]" :label="matrixLabel(current)" :ticks="ticksOf(bars24[current.id])" />
      </div>
    </div>

    <!-- A phone: a row per metric, its bars on the right, unfolding its 24 hours. -->
    <div class="md:hidden">
      <div class="flex items-baseline gap-2.5 pb-1">
        <h2 class="m-0 font-display text-[22px] leading-none font-semibold tracking-[-0.02em]">{{ t("overview.sky.titleShort") }}</h2>
        <span class="eq-label ml-auto">{{ t("overview.sky.hint") }}</span>
      </div>
      <div v-for="cell in cells" :key="cell.id" class="border-t border-line">
        <button
          type="button"
          class="flex min-h-16 w-full cursor-pointer items-center gap-3 py-3 text-left outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :aria-expanded="open === cell.id"
          :aria-controls="`sky-day-${cell.id}`"
          @click="open = open === cell.id ? null : cell.id"
        >
          <span class="flex min-w-0 flex-1 flex-col gap-1.5">
            <span class="eq-label">{{ cell.label }}</span>
            <span class="truncate font-display text-2xl leading-none font-semibold tracking-[-0.02em] tabular-nums" :class="cell.tone">
              {{ cell.value }} <span class="font-sans text-sm font-normal tracking-normal text-faint">{{ cell.short }}</span>
            </span>
            <span class="sr-only">, {{ cell.caption }}</span>
          </span>
          <SkyBars :bars="toPeak(cell.bars)" :label="t('overview.sky.barsLabel', { metric: cell.label, summary: cell.summary })" class="h-9 w-[38%] shrink-0" />
          <ChevronRight class="size-4 shrink-0 text-faint transition-transform" :class="open === cell.id ? 'rotate-90' : ''" aria-hidden="true" />
        </button>
        <div v-if="open === cell.id" :id="`sky-day-${cell.id}`" class="flex flex-col gap-2.5 pt-1 pb-4">
          <span class="text-[13px] text-mute">{{ noteOf(cell.id) }}</span>
          <DotMatrix :bars="bars24[cell.id]" :rows="8" :label="matrixLabel(cell)" :ticks="ticksOf(bars24[cell.id])" />
        </div>
      </div>
      <span class="block border-t border-line" />
    </div>

    <p v-if="error" class="pt-3 text-[13px] text-bad" role="alert">{{ t("overview.sky.error", { error }) }}</p>
  </section>
</template>
