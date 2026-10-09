<script setup lang="ts">
import type { HTMLAttributes } from "vue"
import FadeScroll from "@/components/FadeScroll.vue"
import { cn } from "@/lib/utils"

const props = defineProps<{
  class?: HTMLAttributes["class"]
}>()
</script>

<!-- Nebula: the table scrolls across when it is wider than its box, its edges fading out where there is more to see. -->
<template>
  <FadeScroll axis="x" data-slot="table-container" class="relative w-full">
    <table data-slot="table" :class="cn('w-full caption-bottom text-sm', props.class)">
      <slot />
    </table>
  </FadeScroll>
</template>
