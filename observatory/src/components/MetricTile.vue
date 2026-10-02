<script setup lang="ts">
// One figure of the last sample: what it is, its value, and what it is out of.
defineProps<{ label: string; value: string; detail?: string }>();
</script>

<template>
  <div class="rounded-lg border bg-card p-3">
    <div class="text-xs text-muted-foreground">{{ label }}</div>
    <div class="text-xl font-semibold tabular-nums">{{ value }}</div>
    <div v-if="detail" class="truncate text-xs text-muted-foreground tabular-nums">{{ detail }}</div>
  </div>
</template>
