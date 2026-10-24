<script setup lang="ts">
import type { TabsListProps } from "reka-ui"
import type { HTMLAttributes } from "vue"
import { reactiveOmit } from "@vueuse/core"
import { TabsList } from "reka-ui"
import { cn } from "@/lib/utils"

const props = defineProps<TabsListProps & { class?: HTMLAttributes["class"] }>()

const delegatedProps = reactiveOmit(props, "class")
</script>

<template>
  <TabsList
    data-slot="tabs-list"
    v-bind="delegatedProps"
    :class="cn(
      'text-mute inline-flex h-11.5 w-fit max-w-full items-stretch justify-start gap-0.5 overflow-x-auto border-b border-line [scrollbar-width:none]',
      props.class,
    )"
  >
    <slot />
  </TabsList>
</template>
