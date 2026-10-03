<script setup lang="ts">
import LiveDot from "@/components/LiveDot.vue";
import { Badge } from "@/components/ui/badge";

// The state of a Proto, a service, a Claude session, a volume, the result of an action or the status
// of a Pulse, with the dot of its tone (lib/status.ts).
defineProps<{ state: string; label?: string }>();
</script>

<template>
  <Badge variant="outline" class="gap-1.5 font-normal">
    <LiveDot :state="state" />
    {{ label ?? state }}
  </Badge>
</template>
