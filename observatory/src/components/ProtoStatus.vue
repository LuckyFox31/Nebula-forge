<script setup lang="ts">
import { computed } from "vue";
import type { ProtoStatus } from "../../shared/protos";
import { Badge } from "@/components/ui/badge";

const props = defineProps<{ status: ProtoStatus }>();

const looks = {
  running: { label: "Running", dot: "bg-emerald-500" },
  partial: { label: "Partial", dot: "bg-amber-500" },
  stopped: { label: "Stopped", dot: "bg-muted-foreground" },
} as const;

const look = computed(() => looks[props.status] ?? looks.stopped);
</script>

<template>
  <Badge variant="outline">
    <span class="size-2 rounded-full" :class="look.dot" aria-hidden="true" />
    {{ look.label }}
  </Badge>
</template>
