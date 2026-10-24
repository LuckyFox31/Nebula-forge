<script setup lang="ts">
// A card of the side column of a tab of the page of a Proto (spec #195, mockup Proto): raised, 20 px of
// radius, outlined by the line; its title in Outfit 18 px, an optional icon before it (slot icon) and,
// pushed to the right, a chip or a figure (slot aside, "LIVE", "1.5 of 4 GB"); its content under it,
// 14 px apart. The Claude session, the memory, the isolation of the Overview; the forms beside a list
// ("Expose a service", "Install a Skill", "Blueprint").
const props = withDefaults(
  defineProps<{
    /** The id of its heading: the card points at it (aria-labelledby). Unique on the page. */
    id: string;
    title?: string;
    /** The element of the card: a section, or a form that holds its own fields. */
    as?: "section" | "form" | "div";
  }>(),
  { title: undefined, as: "section" },
);
</script>

<template>
  <component
    :is="props.as"
    class="flex min-w-0 flex-col gap-3.5 rounded-card bg-raise p-5 shadow-[inset_0_0_0_1px_var(--line)]"
    :aria-labelledby="props.id"
  >
    <div class="flex items-center gap-2.5">
      <slot name="icon" />
      <h2 :id="props.id" class="m-0 font-display text-lg leading-none font-semibold">
        <slot name="title">{{ props.title }}</slot>
      </h2>
      <span v-if="$slots.aside" class="ml-auto flex items-center gap-2">
        <slot name="aside" />
      </span>
    </div>
    <slot />
  </component>
</template>
