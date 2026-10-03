<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { CalendarClock } from "@lucide/vue";
import { fromOnCalendar, nextRuns, type Planning, type PlanningMode, toOnCalendar, valid, WEEKDAYS, type Weekday } from "../../../shared/planning";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { Locale } from "@/i18n";
import { describePlanning } from "@/lib/planning-phrase";
import { useSessionStore } from "@/stores/session";

// The Planning of a Pulsar without the syntax of systemd: a simple mode, its readable phrase and its
// next three runs in the time zone of Nebula; or the Advanced mode, the OnCalendar= expression as is,
// which only the server judges. An expression no simple mode writes back the same opens in Advanced.
const schedule = defineModel<string>({ required: true });
defineProps<{ id: string; error?: string | null }>();
const { t, locale } = useI18n();
const session = useSessionStore();
const timezone = computed(() => session.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone);

type Mode = PlanningMode | "advanced";
const initial = fromOnCalendar(schedule.value);
const mode = ref<Mode>(initial ? initial.mode : schedule.value ? "advanced" : "daily");
const minute = ref(initial && initial.mode !== "hourly" ? initial.minute : initial?.minute ?? 0);
const time = ref(initial && initial.mode !== "hourly" ? `${pad(initial.hour)}:${pad(initial.minute)}` : "03:00");
const days = ref<Weekday[]>(initial?.mode === "weekly" ? initial.days : ["Mon"]);
const day = ref(initial?.mode === "monthly" ? initial.day : 1);
const advanced = ref(initial ? "" : schedule.value);

function pad(value: number) {
  return String(value).padStart(2, "0");
}

const planning = computed<Planning | null>(() => {
  const [hour, minuteOfTime] = time.value.split(":").map(Number) as [number, number];
  switch (mode.value) {
    case "hourly":
      return { mode: "hourly", minute: Number(minute.value) };
    case "daily":
      return { mode: "daily", hour, minute: minuteOfTime };
    case "weekly":
      return { mode: "weekly", days: days.value, hour, minute: minuteOfTime };
    case "monthly":
      return { mode: "monthly", day: Number(day.value), hour, minute: minuteOfTime };
    default:
      return null;
  }
});
const usable = computed(() => planning.value !== null && valid(planning.value));

// The expression follows the picker: an incomplete Planning (no day chosen) keeps the last one.
watch(
  [mode, planning, advanced],
  () => {
    if (mode.value === "advanced") schedule.value = advanced.value;
    else if (usable.value) schedule.value = toOnCalendar(planning.value!);
  },
  { immediate: true },
);

// Going to the Advanced mode starts from the expression of the simple one; coming back, from what it
// reads of the expression typed, if a simple mode writes it.
watch(mode, (next, previous) => {
  if (next === "advanced" && previous !== "advanced" && usable.value) advanced.value = toOnCalendar(planning.value!);
});

const phrase = computed(() => (usable.value ? describePlanning(planning.value!, locale.value as Locale) : ""));
const runs = computed(() => (usable.value ? nextRuns(planning.value!, Date.now(), timezone.value, 3) : []));
const formatRun = (at: number) =>
  new Date(at).toLocaleString(locale.value, { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", timeZone: timezone.value });
const dayLabel = (weekday: Weekday) =>
  new Intl.DateTimeFormat(locale.value, { weekday: "short", timeZone: "UTC" }).format(new Date(Date.UTC(2024, 0, 1 + WEEKDAYS.indexOf(weekday))));
const MODES: Mode[] = ["hourly", "daily", "weekly", "monthly", "advanced"];
</script>

<template>
  <fieldset class="grid gap-3">
    <legend class="mb-2 text-sm font-medium">{{ t("planning.label") }}</legend>
    <ToggleGroup
      type="single"
      variant="outline"
      size="sm"
      class="flex-wrap justify-start"
      :model-value="mode"
      @update:model-value="(value) => value && (mode = value as Mode)"
    >
      <ToggleGroupItem v-for="candidate in MODES" :key="candidate" :value="candidate" class="px-3">{{ t(`planning.modes.${candidate}`) }}</ToggleGroupItem>
    </ToggleGroup>

    <div v-if="mode !== 'advanced'" class="flex flex-wrap items-end gap-3">
      <div v-if="mode === 'weekly'" class="grid gap-1.5">
        <Label>{{ t("planning.days") }}</Label>
        <ToggleGroup type="multiple" variant="outline" size="sm" :model-value="days" @update:model-value="(value) => (days = value as Weekday[])">
          <ToggleGroupItem v-for="weekday in WEEKDAYS" :key="weekday" :value="weekday" class="w-11 capitalize">{{ dayLabel(weekday) }}</ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div v-if="mode === 'monthly'" class="grid gap-1.5">
        <Label :for="`${id}-day`">{{ t("planning.dayOfMonth") }}</Label>
        <Input :id="`${id}-day`" v-model.number="day" type="number" min="1" max="31" class="w-20" />
      </div>
      <div v-if="mode === 'hourly'" class="grid gap-1.5">
        <Label :for="`${id}-minute`">{{ t("planning.minute") }}</Label>
        <Input :id="`${id}-minute`" v-model.number="minute" type="number" min="0" max="59" class="w-20" />
      </div>
      <div v-else class="grid gap-1.5">
        <Label :for="`${id}-time`">{{ t("planning.time") }}</Label>
        <Input :id="`${id}-time`" v-model="time" type="time" required class="w-32" />
      </div>
    </div>
    <div v-else class="grid gap-1.5">
      <Label :for="`${id}-expression`">{{ t("planning.expression") }}</Label>
      <Input
        :id="`${id}-expression`"
        v-model="advanced"
        class="font-mono"
        placeholder="*-*-* 03:00:00"
        autocapitalize="none"
        autocomplete="off"
        spellcheck="false"
        required
        :aria-invalid="!!error"
      />
      <p class="text-xs text-muted-foreground">{{ t("planning.expressionHint") }}</p>
    </div>

    <p v-if="mode === 'weekly' && days.length === 0" class="text-sm text-warning">{{ t("planning.noDays") }}</p>
    <div v-if="usable" class="grid gap-1.5 rounded-lg border bg-muted/40 p-3 text-sm">
      <p class="flex items-center gap-2 font-medium">
        <CalendarClock class="size-4 text-primary" aria-hidden="true" />
        {{ phrase }}
      </p>
      <p v-if="mode === 'monthly' && day > 28" class="text-xs text-muted-foreground">{{ t("planning.skipsMonths", { day }) }}</p>
      <p class="text-xs text-muted-foreground">{{ t("planning.nextRuns", { zone: timezone }) }}</p>
      <ul class="grid gap-0.5 text-xs tabular-nums">
        <li v-for="run in runs" :key="run" class="first-letter:uppercase">{{ formatRun(run) }}</li>
      </ul>
      <code class="text-xs text-muted-foreground">{{ schedule }}</code>
    </div>
    <p v-if="error" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ error }}</p>
  </fieldset>
</template>
