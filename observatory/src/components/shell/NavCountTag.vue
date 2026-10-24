<script setup lang="ts">
import type { NavCount } from "@/stores/nav-counts";

// The count of a section, at the end of its entry in the sidebar and the shared menu: a faint figure,
// or a filled chip for an alert (the Inbox). A screen reader hears its label when it has one.
defineProps<{ count: NavCount }>();
</script>

<template>
  <span
    class="ml-auto font-mono text-xs leading-none"
    :class="{
      'font-medium text-faint': count.tone === 'neutral' || !count.tone,
      'rounded-sm bg-warn px-[7px] py-1 font-semibold text-on-warn': count.tone === 'warn',
      'rounded-sm bg-bad px-[7px] py-1 font-semibold text-on-bad': count.tone === 'bad',
    }"
  >
    <span :aria-hidden="count.label ? 'true' : undefined">{{ count.value }}</span>
    <span v-if="count.label" class="sr-only">{{ count.label }}</span>
  </span>
</template>
