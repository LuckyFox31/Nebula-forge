<script setup lang="ts">
import type { Component } from "vue";

// A row of a list of Equinox (inside a RowList): a rule above it, 14 px above and below, then from
// left to right an optional icon in a 40 px tile, the subject (its line and an optional
// description under it), an optional fact in mono (an age, a size) and the actions. The Inbox, the
// lists of the overview, the Guests, the Volumes and the Activity are made of them.
//
// On a phone the actions go under the row, as wide as it, as in the mockup.
//
// as: li by default (in a RowList, which is a ul); a RouterLink (with to) or "a" when the whole row
// leads somewhere, inside a RowList as="div", and then without buttons in its actions.
withDefaults(
  defineProps<{
    as?: string | Component;
    /** The colour of the icon in its tile: the accent for a request, warn, bad, ok or muted. */
    tone?: "highlight" | "warn" | "bad" | "ok" | "mute";
  }>(),
  { as: "li", tone: "mute" },
);

/** The colour of the icon, by tone. */
const ICON: Record<"highlight" | "warn" | "bad" | "ok" | "mute", string> = {
  highlight: "text-highlight",
  warn: "text-warn",
  bad: "text-bad",
  ok: "text-ok",
  mute: "text-mute",
};
</script>

<template>
  <component :is="as" class="flex flex-wrap items-center gap-x-[18px] gap-y-3 border-t border-line py-3.5 text-ink no-underline md:flex-nowrap">
    <span
      v-if="$slots.icon"
      class="grid size-10 shrink-0 place-items-center rounded-lg bg-raise-2 [&_svg:not([class*='size-'])]:size-[18px]"
      :class="ICON[tone]"
      aria-hidden="true"
    >
      <slot name="icon" />
    </span>
    <span class="flex min-w-0 flex-1 flex-col gap-1">
      <span class="text-[15px] leading-snug [&_b]:font-semibold [&_strong]:font-semibold">
        <slot />
      </span>
      <span v-if="$slots.description" class="text-[13px] leading-snug text-mute">
        <slot name="description" />
      </span>
    </span>
    <span v-if="$slots.meta" class="shrink-0 font-mono text-xs font-medium text-faint tabular-nums">
      <slot name="meta" />
    </span>
    <span v-if="$slots.actions" class="flex w-full gap-2 *:flex-1 md:w-auto md:shrink-0 md:justify-end md:*:flex-none">
      <slot name="actions" />
    </span>
  </component>
</template>
