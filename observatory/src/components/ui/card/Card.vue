<script setup lang="ts">
import type { HTMLAttributes } from "vue";
import { cn } from "@/lib/utils";

const props = defineProps<{ class?: HTMLAttributes["class"] }>();
</script>

<template>
  <div :class="cn('bg-raise text-ink flex flex-col gap-5 rounded-card border border-line py-5', props.class)">
    <slot />
  </div>
</template>
