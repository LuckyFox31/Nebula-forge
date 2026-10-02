<script setup lang="ts">
import { computed } from "vue";
import { Badge } from "@/components/ui/badge";

// The state of a Proto (running, partial, stopped) or of a service (running, exited, created...):
// green when it runs, amber on the way, grey otherwise.
const props = defineProps<{ state: string; label?: string }>();

const dotColors: Record<string, string> = {
  running: "bg-emerald-500",
  partial: "bg-amber-500",
  restarting: "bg-amber-500",
  created: "bg-amber-500",
  paused: "bg-amber-500",
};

const dotColor = computed(() => dotColors[props.state] ?? "bg-muted-foreground");
</script>

<template>
  <Badge variant="outline">
    <span class="size-2 rounded-full" :class="dotColor" aria-hidden="true" />
    {{ label ?? state }}
  </Badge>
</template>
