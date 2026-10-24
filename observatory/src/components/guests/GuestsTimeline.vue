<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { Guest } from "../../../shared/guests";
import { currentLocale } from "@/i18n";
import { type DayCell, guestStanding, TIMELINE_DAYS, timelineRow, timelineTicks } from "@/lib/guest-timeline";
import { guestNote } from "@/lib/guests";

// The timeline of the page Guests (Equinox, "The next 30 days"): a row of 30 day cells per Guest, from
// today in the time zone of Nebula, lit while it has access, its last day in the warning colour, a
// permanent access in a paler sky; the email and a note ("ends in 7 days · shop") on its left, above it
// on a phone. Each row of cells is an image with its own description; the note is read as text.
const props = defineProps<{ guests: Guest[]; now: number; timeZone: string }>();
const { t } = useI18n();

const rows = computed(() =>
  props.guests.map((guest) => {
    const standing = guestStanding(guest, props.now);
    const note = guestNote(guest, props.now);
    return { guest, standing, note, cells: timelineRow(guest, props.now, props.timeZone).cells };
  }),
);

const ticks = computed(() =>
  timelineTicks(props.now, props.timeZone).map((tick) => ({
    ...tick,
    label: tick.day === 0 ? t("guestsPage.today") : new Date(tick.wall).toLocaleDateString(currentLocale(), { day: "numeric", month: "short", timeZone: "UTC" }),
  })),
);

/** The fill of a day; differentiated by lightness too: none, pale permanent, access, last day. */
const CELL: Record<DayCell, string> = {
  none: "bg-sky-empty",
  permanent: "bg-sky-2 opacity-50",
  access: "bg-sky-3",
  last: "bg-warn",
};

/** The colour of the note of a Guest, by how its access stands. */
const NOTE = { active: "text-faint", soon: "text-warn", expired: "text-bad" } as const;
</script>

<template>
  <div class="flex flex-col gap-1.5">
    <div class="grid grid-cols-1 items-center gap-x-5 md:grid-cols-[minmax(0,240px)_minmax(0,1fr)]">
      <span class="hidden md:block" aria-hidden="true" />
      <div class="grid gap-[3px] font-mono text-[11px] leading-none font-medium text-faint uppercase" :style="{ gridTemplateColumns: `repeat(${TIMELINE_DAYS}, minmax(0, 1fr))` }" aria-hidden="true">
        <span v-for="tick in ticks" :key="tick.day" class="truncate" :style="{ gridColumn: `span ${tick.span}` }">{{ tick.label }}</span>
      </div>
    </div>
    <ul role="list" class="flex flex-col gap-1.5">
      <li v-for="row in rows" :key="row.guest.email" class="grid grid-cols-1 items-center gap-x-5 gap-y-1.5 max-md:mt-2 md:grid-cols-[minmax(0,240px)_minmax(0,1fr)]">
        <span class="flex min-w-0 flex-col gap-1">
          <span class="truncate text-sm font-medium" :title="row.guest.email">{{ row.guest.email }}</span>
          <span class="truncate text-xs" :class="NOTE[row.standing]" :title="row.note">{{ row.note }}</span>
        </span>
        <div
          class="grid gap-[3px]"
          :style="{ gridTemplateColumns: `repeat(${TIMELINE_DAYS}, minmax(0, 1fr))` }"
          role="img"
          :aria-label="t('guestsPage.timelineLabel', { email: row.guest.email, note: row.note })"
        >
          <span v-for="(cell, day) in row.cells" :key="day" class="h-3.5" :class="CELL[cell]" />
        </div>
      </li>
    </ul>
  </div>
</template>
