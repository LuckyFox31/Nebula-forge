<script setup lang="ts">
import { SectionHeader } from "@/components/equinox";

// A numbered section of the review screen of a repository (spec #195): a rule above it, its number and its title, a fact
// pushed to the right (slot meta: "Never kept by Nebula"), then what it reviews. warn draws it as the mockup draws what
// runs code in the enclosure: a soft warn note outlined in warn. locked keeps it shown but unchangeable, while the
// installation runs or once it ran: a fieldset disables every control in it.
const props = defineProps<{
  index: number;
  title: string;
  /** The id of its heading, for aria-labelledby. */
  id: string;
  warn?: boolean;
  locked?: boolean;
}>();
</script>

<template>
  <section
    :aria-labelledby="props.id"
    class="flex min-w-0 flex-col gap-3.5"
    :class="props.warn ? 'rounded-[18px] bg-warn-soft p-[22px] shadow-[inset_0_0_0_1px_var(--warn)]' : 'border-t border-line pt-6'"
  >
    <SectionHeader :id="props.id" :index="props.index" :title="props.title" :class="props.warn ? '[&>span:first-child]:text-warn' : ''">
      <template v-if="$slots.meta" #action>
        <span class="text-[13px] text-faint">
          <slot name="meta" />
        </span>
      </template>
    </SectionHeader>
    <fieldset :disabled="props.locked" class="m-0 flex min-w-0 flex-col gap-3.5 border-0 p-0" :class="{ 'opacity-75': props.locked }">
      <slot />
    </fieldset>
  </section>
</template>
