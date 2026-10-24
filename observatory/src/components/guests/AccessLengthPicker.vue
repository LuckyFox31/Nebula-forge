<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ACCESS_DURATIONS, type AccessDuration, type AccessLength, DEFAULT_ACCESS_DURATION } from "../../../shared/guests";
import { wallClock } from "../../../shared/planning";
import MonoLabel from "@/components/equinox/MonoLabel.vue";
import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useSessionStore } from "@/stores/session";

// How long an access runs, as the segments of Equinox (Guests-invite): one of the lengths, 1 week by
// default, counted from now, or until the end of a day of the wall clock of Nebula (23:59), which the
// server reads in its time zone. null while that day is not picked.
const length = defineModel<AccessLength | null>({ required: true });
const props = defineProps<{ id: string; invalid?: boolean }>();
const { t } = useI18n();
const session = useSessionStore();
const choice = ref<AccessDuration | "custom">(DEFAULT_ACCESS_DURATION);
const day = ref("");
const zone = computed(() => session.timezone ?? "UTC");
/** Today in the time zone of Nebula, "2026-10-24": no earlier day can be picked. */
const today = computed(() => new Date(wallClock(Date.now(), zone.value)).toISOString().slice(0, 10));

watch(
  [choice, day],
  () => {
    length.value = choice.value === "custom" ? (day.value ? { until: `${day.value}T23:59` } : null) : { duration: choice.value };
  },
  { immediate: true },
);

const options = [...ACCESS_DURATIONS, "custom" as const];

/** A segment cannot be unpressed: the length stays chosen. */
function choose(value: unknown) {
  if (typeof value === "string" && value) choice.value = value as AccessDuration | "custom";
}
</script>

<template>
  <div class="flex min-w-0 flex-col gap-2.5">
    <MonoLabel :id="`${props.id}-label`">{{ t("guests.length") }}</MonoLabel>
    <ToggleGroup
      type="single"
      class="flex-wrap justify-start"
      :model-value="choice"
      :aria-label="t('guestsPage.lengthLabel')"
      :aria-invalid="invalid || undefined"
      @update:model-value="choose"
    >
      <ToggleGroupItem v-for="option in options" :key="option" :value="option" class="max-sm:h-11">
        {{ t(`guests.durations.${option}`) }}
      </ToggleGroupItem>
    </ToggleGroup>
    <template v-if="choice === 'custom'">
      <label :for="`${props.id}-until`" class="sr-only">{{ t("guests.until") }}</label>
      <Input :id="`${props.id}-until`" v-model="day" type="date" :min="today" required class="h-11" :aria-invalid="invalid || undefined" />
      <p class="text-xs text-faint">{{ t("guestsPage.untilZone", { zone }) }}</p>
    </template>
    <p v-else-if="choice !== 'permanent'" class="text-xs text-faint">{{ t("guestsPage.fromNowZone", { zone }) }}</p>
  </div>
</template>
