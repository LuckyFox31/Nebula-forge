<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { ActivityDays } from "../../../shared/activity";
import { type CalendarCell, noonOf, yearCalendar } from "@/lib/activity-calendar";
import { currentLocale } from "@/i18n";

// The calendar of the year on the Activity page (spec #195, mockup Activity): a square per day, a column per week from
// Monday to Sunday, coloured by how much happened on the days the journal keeps (sky-1 to sky-4), outlined in red on a
// day with a refusal, outlined thin on the days older than the 90 days of the retention ("not kept"), greyed on the days
// to come. Readers get one sentence for the whole grid; each square has its figures in a tooltip for the pointer.
const props = defineProps<{ days: ActivityDays }>();
const { t } = useI18n();

const calendar = computed(() => yearCalendar(props.days));

/** A day as a tooltip says it, in the language of the interface: "Fri 23 Oct". */
function dateLabel(day: string): string {
  return new Date(noonOf(day)).toLocaleDateString(currentLocale(), { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
}

/** The label of each month above its column, in the language of the interface. */
const months = computed(() =>
  calendar.value.months.map(({ month, week }) => ({
    week,
    label: new Date(Date.UTC(calendar.value.year, month, 15)).toLocaleDateString(currentLocale(), { month: "short", timeZone: "UTC" }).replace(".", ""),
  })),
);

/** Monday, Wednesday, Friday and Sunday, beside their rows; the other rows unlabelled. */
const weekdays = computed(() =>
  // Monday 5 January 2026 to Sunday 11 January.
  Array.from({ length: 7 }, (_, index) =>
    index % 2 === 0 ? new Date(Date.UTC(2026, 0, 5 + index, 12)).toLocaleDateString(currentLocale(), { weekday: "short", timeZone: "UTC" }).replace(".", "") : "",
  ),
);

/** The fill of a square, by its state and how much happened. */
function fill(cell: CalendarCell): string {
  if (cell.state === "outside" || cell.state === "purged") return "bg-transparent";
  if (cell.state === "future") return "bg-sky-empty opacity-60";
  return ["bg-sky-empty", "bg-sky-1", "bg-sky-2", "bg-sky-3", "bg-sky-4"][cell.level]!;
}

/** Its outline: thin for a day not kept, red for a refusal, ink around today. */
function outline(cell: CalendarCell): string | undefined {
  const lines: string[] = [];
  if (cell.state === "purged") lines.push("inset 0 0 0 1px var(--line)");
  if (cell.refusals > 0) lines.push("inset 0 0 0 2px var(--bad)");
  if (cell.today) lines.push("0 0 0 2px var(--ink)");
  return lines.length ? lines.join(", ") : undefined;
}

/** What the pointer reads on a square. */
function title(cell: CalendarCell): string | undefined {
  const date = dateLabel(cell.day);
  if (cell.state === "outside") return undefined;
  if (cell.state === "future") return t("activityPage.cellToCome", { date });
  if (cell.state === "purged") return t("activityPage.cellNotKept", { date });
  const actions = t("activityPage.cellActions", { date, n: cell.count }, cell.count);
  return cell.refusals > 0 ? t("activityPage.cellRefused", { actions, n: cell.refusals }) : actions;
}

const label = computed(() =>
  t("activityPage.calendarLabel", {
    year: calendar.value.year,
    refusals: t("activityPage.calendarRefusals", { n: calendar.value.refusalDays }, calendar.value.refusalDays),
  }),
);
const columns = computed(() => ({ gridTemplateColumns: `repeat(${calendar.value.weeks}, minmax(0, 1fr))` }));
</script>

<template>
  <div class="flex flex-col gap-3.5">
    <div class="grid grid-cols-[22px_minmax(0,1fr)] gap-x-1.5 gap-y-1 md:grid-cols-[34px_minmax(0,1fr)] md:gap-x-2.5 md:gap-y-1.5" role="img" :aria-label="label">
      <span />
      <div class="grid gap-[2px] font-mono text-[8px] leading-none text-faint uppercase md:gap-[3px] md:text-[10px] md:tracking-[0.06em]" :style="columns" aria-hidden="true">
        <span v-for="month in months" :key="month.week" class="whitespace-nowrap" :style="{ gridColumnStart: month.week + 1, gridRowStart: 1 }">{{ month.label }}</span>
      </div>
      <div class="grid grid-rows-7 items-center gap-[2px] font-mono text-[8px] leading-none text-faint uppercase md:gap-[3px] md:text-[10px]" aria-hidden="true">
        <span v-for="(weekday, index) in weekdays" :key="index">{{ weekday }}</span>
      </div>
      <div class="grid grid-flow-col grid-rows-7 gap-[2px] md:gap-[3px]" :style="columns" aria-hidden="true">
        <span
          v-for="cell in calendar.cells"
          :key="cell.day"
          class="aspect-square rounded-[2px]"
          :class="fill(cell)"
          :style="{ boxShadow: outline(cell) }"
          :title="title(cell)"
        />
      </div>
    </div>
    <div class="flex flex-wrap items-center gap-x-[18px] gap-y-2 font-mono text-[11px] leading-none font-medium text-faint uppercase" aria-hidden="true">
      <span class="inline-flex items-center gap-1">
        {{ t("activityPage.less") }}
        <span class="size-3 rounded-[2px] bg-sky-1" />
        <span class="size-3 rounded-[2px] bg-sky-2" />
        <span class="size-3 rounded-[2px] bg-sky-3" />
        <span class="size-3 rounded-[2px] bg-sky-4" />
        {{ t("activityPage.more") }}
      </span>
      <span class="inline-flex items-center gap-1.5"><span class="size-3 rounded-[2px] bg-sky-2 shadow-[inset_0_0_0_2px_var(--bad)]" />{{ t("activityPage.aRefusal") }}</span>
      <span class="inline-flex items-center gap-1.5"><span class="size-3 rounded-[2px] shadow-[inset_0_0_0_1px_var(--line)]" />{{ t("activityPage.notKept") }}</span>
      <span class="inline-flex items-center gap-1.5"><span class="size-3 rounded-[2px] bg-sky-empty opacity-60" />{{ t("activityPage.toCome") }}</span>
    </div>
  </div>
</template>
