<script setup lang="ts">
import { computed } from "vue";
import { Badge } from "@/components/ui/badge";

// The state of a Proto (running, partial, stopped), of a service (running, exited, created...), of a
// Claude session (active, inactive, failed...), of a volume (orphan) or the result of an action (succeeded, failed): green
// when it runs or succeeded, amber on the way, red when it failed, grey otherwise.
const props = defineProps<{ state: string; label?: string }>();

const dotColors: Record<string, string> = {
  running: "bg-emerald-500",
  active: "bg-emerald-500",
  activating: "bg-amber-500",
  deactivating: "bg-amber-500",
  partial: "bg-amber-500",
  restarting: "bg-amber-500",
  created: "bg-amber-500",
  paused: "bg-amber-500",
  succeeded: "bg-emerald-500",
  failed: "bg-destructive",
  orphan: "bg-amber-500",
};

const dotColor = computed(() => dotColors[props.state] ?? "bg-muted-foreground");
</script>

<template>
  <Badge variant="outline">
    <span class="size-2 rounded-full" :class="dotColor" aria-hidden="true" />
    {{ label ?? state }}
  </Badge>
</template>
