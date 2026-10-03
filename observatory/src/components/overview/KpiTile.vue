<script setup lang="ts">
import { computed, type Component } from "vue";
import { usePreferredReducedMotion, useTransition } from "@vueuse/core";
import { Skeleton } from "@/components/ui/skeleton";

// One key figure: its icon, its value, animated as it changes, and what it is out of. A share (from 0
// to 1) also shows as a bar, amber then red as it fills up.
const props = defineProps<{
  label: string;
  icon: Component;
  /** null while it is not known yet: a skeleton. */
  value: number | null;
  format: (value: number) => string;
  detail?: string;
  share?: number;
  /** A word rather than a number, such as "All paused". */
  text?: string;
  tone?: "default" | "warning" | "danger" | "success";
}>();

const reduced = usePreferredReducedMotion();
const shown = useTransition(
  computed(() => props.value ?? 0),
  { duration: computed(() => (reduced.value === "reduce" ? 0 : 700)), transition: [0.22, 1, 0.36, 1] },
);
const barTone = computed(() => {
  if (props.share === undefined) return "";
  if (props.share >= 0.95) return "bg-destructive";
  if (props.share >= 0.85) return "bg-warning";
  return "nebula-gradient";
});
const toneText = {
  default: "",
  warning: "text-warning",
  danger: "text-destructive",
  success: "text-success",
};
</script>

<template>
  <div class="group relative flex flex-col gap-1.5 overflow-hidden rounded-xl border bg-card px-4 py-3 card-elevated transition-transform duration-200 hover:-translate-y-0.5">
    <div class="flex items-center justify-between gap-2 text-sm text-muted-foreground">
      <span class="truncate">{{ label }}</span>
      <component :is="icon" class="size-4 shrink-0 opacity-70" aria-hidden="true" />
    </div>
    <Skeleton v-if="value === null && text === undefined" class="h-8 w-20" />
    <div v-else class="text-2xl font-semibold tracking-tight tabular-nums" :class="toneText[tone ?? 'default']">
      {{ text ?? format(shown) }}
    </div>
    <div v-if="share !== undefined" class="h-1 overflow-hidden rounded-full bg-muted" aria-hidden="true">
      <div class="h-full rounded-full transition-[width] duration-700" :class="barTone" :style="{ width: `${Math.min(100, share * 100)}%` }" />
    </div>
    <div v-if="detail" class="truncate text-xs text-muted-foreground tabular-nums">{{ detail }}</div>
  </div>
</template>
