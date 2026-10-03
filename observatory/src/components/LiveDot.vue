<script setup lang="ts">
import { computed } from "vue";
import { isLive, toneOf } from "@/lib/status";

// The dot of a state, in its tone: it pulses on what runs.
const props = defineProps<{ state: string }>();
const tone = computed(() => toneOf(props.state));
const colors = { success: "bg-success", warning: "bg-warning", danger: "bg-destructive", muted: "bg-muted-foreground/60" };
</script>

<template>
  <span class="relative inline-flex size-2 shrink-0" aria-hidden="true">
    <span v-if="isLive(state)" class="absolute inset-0 rounded-full animate-live" :class="colors[tone]" />
    <span class="relative inline-flex size-2 rounded-full" :class="colors[tone]" />
  </span>
</template>
