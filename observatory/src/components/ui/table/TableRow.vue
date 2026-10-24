<script setup lang="ts">
import type { HTMLAttributes } from "vue"
import { cn } from "@/lib/utils"

const props = defineProps<{
  class?: HTMLAttributes["class"]
}>()
</script>

<template>
  <tr
    data-slot="table-row"
    :class="cn('hover:bg-raise-2/60 data-[state=selected]:bg-nav-on border-b border-line transition-colors', props.class)"
  >
    <slot />
  </tr>
</template>
