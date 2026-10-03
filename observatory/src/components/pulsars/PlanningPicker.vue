<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { CalendarClock } from "@lucide/vue";
import { fromOnCalendar, nextRuns, pad, type Planning, type PlanningMode, toOnCalendar, valid, WEEKDAYS, type Weekday } from "../../../shared/planning";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { Locale } from "@/i18n";
import { dayName, describePlanning } from "@/lib/planning-phrase";
import { useSessionStore } from "@/stores/session";

// The Planning of a Pulsar as a sentence to complete: "Repeat [every day] at [03:00]", its readable
// phrase and its next runs in the time zone of Nebula. The Advanced mode takes the OnCalendar=
// expression as is, which only the server judges; an expression no simple mode writes back the same
// opens there.
const schedule = defineModel<string>({ required: true });
const props = defineProps<{ id: string; error?: string | null }>();
const { t, locale } = useI18n();
const session = useSessionStore();
// The time zone of Nebula, given by the session: the next runs show only once it is known.
const timezone = computed(() => session.timezone);

type Mode = PlanningMode | "advanced";
const MODES: Mode[] = ["hourly", "daily", "weekly", "monthly", "advanced"];
const initial = fromOnCalendar(schedule.value);
const mode = ref<Mode>(initial ? initial.mode : schedule.value ? "advanced" : "daily");
const minute = ref(initial?.minute ?? 0);
const time = ref(initial && initial.mode !== "hourly" ? `${pad(initial.hour)}:${pad(initial.minute)}` : "03:00");
const days = ref<Weekday[]>(initial?.mode === "weekly" ? initial.days : ["Mon"]);
const day = ref(initial?.mode === "monthly" ? initial.day : 1);
const advanced = ref(initial ? "" : schedule.value);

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

// Going to the Advanced mode starts from the expression of the simple one.
watch(mode, (next, previous) => {
  if (next === "advanced" && previous !== "advanced" && usable.value) advanced.value = toOnCalendar(planning.value!);
});

const phrase = computed(() => (usable.value ? describePlanning(planning.value!, locale.value as Locale) : ""));
const runs = computed(() => (usable.value && timezone.value ? nextRuns(planning.value!, Date.now(), timezone.value, 3) : []));
const formatRun = (at: number) =>
  new Date(at).toLocaleString(locale.value, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: timezone.value ?? undefined });
const inputClass = "h-9 w-20 tabular-nums";
</script>

<template>
  <div class="grid gap-3">
    <div class="flex flex-wrap items-center gap-2 text-sm">
      <span class="text-muted-foreground">{{ t("planning.repeat") }}</span>
      <Select v-model="mode">
        <SelectTrigger :id="`${id}-mode`" class="min-w-44" :aria-label="t('planning.label')">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem v-for="candidate in MODES" :key="candidate" :value="candidate">{{ t(`planning.modes.${candidate}`) }}</SelectItem>
        </SelectContent>
      </Select>

      <template v-if="mode === 'hourly'">
        <label :for="`${id}-minute`" class="text-muted-foreground">{{ t("planning.minute") }}</label>
        <Input :id="`${id}-minute`" v-model.number="minute" type="number" min="0" max="59" :class="inputClass" />
      </template>
      <template v-else-if="mode === 'monthly'">
        <label :for="`${id}-day`" class="text-muted-foreground">{{ t("planning.dayOfMonth") }}</label>
        <Input :id="`${id}-day`" v-model.number="day" type="number" min="1" max="31" :class="inputClass" />
      </template>
      <template v-if="mode !== 'hourly' && mode !== 'advanced'">
        <label :for="`${id}-time`" class="text-muted-foreground">{{ t("planning.time") }}</label>
        <Input :id="`${id}-time`" v-model="time" type="time" required class="h-9 w-28 tabular-nums" />
      </template>
    </div>

    <ToggleGroup
      v-if="mode === 'weekly'"
      type="multiple"
      variant="outline"
      size="sm"
      class="flex-wrap justify-start"
      :aria-label="t('planning.days')"
      :model-value="days"
      @update:model-value="(value) => (days = value as Weekday[])"
    >
      <ToggleGroupItem v-for="weekday in WEEKDAYS" :key="weekday" :value="weekday" class="w-12 capitalize">{{ dayName(weekday, locale, "short") }}</ToggleGroupItem>
    </ToggleGroup>

    <div v-if="mode === 'advanced'" class="grid gap-1.5">
      <Input
        :id="`${id}-expression`"
        v-model="advanced"
        class="font-mono"
        placeholder="*-*-* 03:00:00"
        autocapitalize="none"
        autocomplete="off"
        spellcheck="false"
        required
        :aria-label="t('planning.expression')"
        :aria-invalid="!!props.error"
      />
      <p class="text-xs text-muted-foreground">{{ t("planning.expressionHint") }}</p>
    </div>

    <p v-if="mode === 'weekly' && days.length === 0" class="text-sm text-warning">{{ t("planning.noDays") }}</p>
    <div v-if="usable" class="grid gap-0.5 rounded-lg bg-primary/5 px-3 py-2.5 text-sm ring-1 ring-primary/15">
      <p class="flex items-center gap-2 font-medium">
        <CalendarClock class="size-4 shrink-0 text-primary" aria-hidden="true" />
        {{ phrase }}
      </p>
      <p v-if="runs.length" class="pl-6 text-xs text-muted-foreground tabular-nums">
        {{ t("planning.nextRuns", { zone: timezone, runs: runs.map(formatRun).join(" · ") }) }}
      </p>
      <p v-if="mode === 'monthly' && day > 28" class="pl-6 text-xs text-muted-foreground">{{ t("planning.skipsMonths", { day }) }}</p>
    </div>
    <p v-if="error" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ error }}</p>
  </div>
</template>
