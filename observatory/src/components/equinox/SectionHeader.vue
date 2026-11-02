<script setup lang="ts">
import { computed } from "vue";

// The head of a section of Equinox: its number in a mono label ("01"), when it has one, its title in Outfit
// 28 px, then an optional count in a filled chip, an optional fact in mono (slot meta, "5 / 6
// running") and, pushed to the right, an optional action (slot action, "All Protos →").
//
// The number only orders the page for the eye: hidden from readers, who have the headings. The
// title is a real heading (h2 by default): give it an id and point the section at it,
// <section aria-labelledby="…">.
const props = withDefaults(
  defineProps<{
    /** The place of the section on its page, from 1: drawn on two digits; no number without it. */
    index?: number;
    title: string;
    /** The id of the heading, for the aria-labelledby of the section. */
    id?: string;
    /** The level of the heading. */
    as?: "h2" | "h3";
    /** A count beside the title (the items of the Inbox); hidden when null or absent. */
    count?: number | null;
    /** The colour of the count: warn when it asks for action, neutral otherwise. */
    countTone?: "warn" | "bad" | "neutral";
    /** What the count is, for readers ("4 waiting"); the bare figure otherwise. */
    countLabel?: string;
  }>(),
  { as: "h2", countTone: "warn" },
);

const number = computed(() => (props.index === undefined ? null : String(props.index).padStart(2, "0")));

/** The fill and the text of the count, by tone. */
const COUNT: Record<"warn" | "bad" | "neutral", string> = {
  warn: "bg-warn text-on-warn",
  bad: "bg-bad text-on-bad",
  neutral: "bg-raise-2 text-ink",
};
</script>

<template>
  <div class="flex flex-wrap items-baseline gap-x-4 gap-y-2">
    <span v-if="number" class="eq-label" aria-hidden="true">{{ number }}</span>
    <component :is="props.as" :id="props.id" class="m-0 font-display text-[28px] leading-none font-semibold tracking-[-0.02em]">
      <slot>{{ props.title }}</slot>
    </component>
    <span
      v-if="props.count !== null && props.count !== undefined"
      class="self-center rounded-sm px-[7px] py-1 font-mono text-xs leading-none font-semibold tabular-nums"
      :class="COUNT[props.countTone]"
    >
      <span :aria-hidden="props.countLabel ? 'true' : undefined">{{ props.count }}</span>
      <span v-if="props.countLabel" class="sr-only">{{ props.countLabel }}</span>
    </span>
    <span v-if="$slots.meta" class="eq-mono text-faint">
      <slot name="meta" />
    </span>
    <span v-if="$slots.action" class="ml-auto">
      <slot name="action" />
    </span>
  </div>
</template>
