<script setup lang="ts">
// A section of a tab of the page of a Proto (spec #195, mockup Proto): its title in Outfit 24 px, an
// optional count in faint mono beside it, then, pushed to the right, a fact in a mono label (slot meta,
// "Last 24 h · its enclosure and containers", "Behind Cloudflare Access") and an action (slot action,
// "Logs →", "All of shop →"); its content under it. Unnumbered, unlike the sections of the overview:
// the tabs already order the page.
//
// The title is a real h2 (the page has its h1, the name of the Proto); the section is named by it.
const props = defineProps<{
  /** The id of its heading: the section points at it (aria-labelledby). Unique on the page. */
  id: string;
  title?: string;
  /** A count beside the title, or a short fact in its place ("1.8 GB", ".env"); hidden when null or absent. */
  count?: number | string | null;
}>();
</script>

<template>
  <section class="flex min-w-0 flex-col gap-3.5" :aria-labelledby="props.id">
    <div class="flex flex-wrap items-baseline gap-x-3 gap-y-2">
      <h2 :id="props.id" class="m-0 font-display text-2xl leading-none font-semibold tracking-[-0.02em]">
        <slot name="title">{{ props.title }}</slot>
      </h2>
      <span v-if="props.count !== null && props.count !== undefined" class="font-mono text-xs font-medium text-faint tabular-nums">{{ props.count }}</span>
      <div v-if="$slots.meta || $slots.action" class="ml-auto flex flex-wrap items-center gap-3">
        <span v-if="$slots.meta" class="eq-label"><slot name="meta" /></span>
        <slot name="action" />
      </div>
    </div>
    <slot />
  </section>
</template>
