<script setup lang="ts">
import type { ProtoStatus } from "../../shared/protos";
import StateBadge from "@/components/StateBadge.vue";

defineProps<{ status: ProtoStatus }>();

const labels: Record<ProtoStatus, string> = { running: "Running", partial: "Partial", stopped: "Stopped" };
</script>

<template>
  <StateBadge :state="status" :label="labels[status] ?? status" />
</template>
