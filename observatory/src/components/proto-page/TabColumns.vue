<script setup lang="ts">
// The layout of a tab of the page of a Proto (spec #195, mockup Proto), one of two:
//   wide   a main column (8 of 12) and a side column (4 of 12) of cards, 28 px apart, from xl; one
//          column under it, the side after the main. Overview, Previews, Sharing, Variables…
//   split  a list on the left (300 px) and what is picked on the right, from lg; one column under
//          it. Services and logs, Pulsars.
// The default slot is the main column (or the list), the slot aside the side column (or what is
// picked); the slot after, the whole width under both (the danger zone of the Overview).
const props = withDefaults(defineProps<{ layout?: "wide" | "split" }>(), { layout: "wide" });
</script>

<template>
  <div
    class="grid grid-cols-1 items-start gap-7 *:min-w-0"
    :class="props.layout === 'wide' ? 'xl:grid-cols-12' : 'lg:grid-cols-[300px_minmax(0,1fr)]'"
  >
    <div class="flex flex-col gap-7" :class="props.layout === 'wide' ? 'xl:col-span-8' : ''">
      <slot />
    </div>
    <div v-if="$slots.aside" class="flex flex-col" :class="props.layout === 'wide' ? 'gap-5 xl:col-span-4' : 'gap-7'">
      <slot name="aside" />
    </div>
    <div v-if="$slots.after" :class="props.layout === 'wide' ? 'xl:col-span-12' : 'lg:col-span-2'">
      <slot name="after" />
    </div>
  </div>
</template>
