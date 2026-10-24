<script setup lang="ts">
import type { HTMLAttributes } from "vue";
import { cn } from "@/lib/utils";

const props = defineProps<{ class?: HTMLAttributes["class"] }>();
</script>

<template>
  <div :class="cn('font-display text-lg leading-tight font-semibold tracking-[-0.02em]', props.class)">
    <slot />
  </div>
</template>
