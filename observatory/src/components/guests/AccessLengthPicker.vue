<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ACCESS_DURATIONS, type AccessDuration, type AccessLength, DEFAULT_ACCESS_DURATION } from "../../../shared/guests";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useSessionStore } from "@/stores/session";

// How long an access runs: one of the lengths, 1 week by default, or until a date and a time of the
// wall clock of Nebula, which the server reads in its time zone. null while that date is not typed.
const length = defineModel<AccessLength | null>({ required: true });
const props = defineProps<{ id: string; invalid?: boolean }>();
const { t } = useI18n();
const session = useSessionStore();
const choice = ref<AccessDuration | "custom">(DEFAULT_ACCESS_DURATION);
const until = ref("");

watch(
  [choice, until],
  () => {
    length.value = choice.value === "custom" ? (until.value ? { until: until.value } : null) : { duration: choice.value };
  },
  { immediate: true },
);

const options = computed(() => [...ACCESS_DURATIONS, "custom" as const]);
const selectClass =
  "h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive dark:bg-input/30";
</script>

<template>
  <div class="grid gap-2">
    <Label :for="props.id">{{ t("guests.length") }}</Label>
    <select :id="props.id" v-model="choice" :class="selectClass" :aria-invalid="invalid || undefined">
      <option v-for="option in options" :key="option" :value="option">{{ t(`guests.durations.${option}`) }}</option>
    </select>
    <template v-if="choice === 'custom'">
      <Label :for="`${props.id}-until`" class="sr-only">{{ t("guests.until") }}</Label>
      <Input :id="`${props.id}-until`" v-model="until" type="datetime-local" required :aria-invalid="invalid || undefined" />
      <p class="text-sm text-muted-foreground">{{ t("guests.untilHint", { zone: session.timezone ?? "UTC" }) }}</p>
    </template>
    <p v-else-if="choice !== 'permanent'" class="text-sm text-muted-foreground">{{ t("guests.fromNow") }}</p>
  </div>
</template>
