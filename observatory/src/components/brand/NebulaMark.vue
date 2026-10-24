<script setup lang="ts">
import { useId } from "vue";
import { MARK_SHAPES, MARK_VIEW_BOX } from "./shapes";

// The mark of Nebula (an arc and two stars), drawn inline from the maintainer's SVG: sharp at every
// size, and one drawing for both themes, its gradient being that of the tokens --logo-from and
// --logo-to (white to lavender in dark, night to indigo in light). Its height follows its width
// (class size-8, w-10…).
//
// Decorative by default, the name of Nebula being written beside it; with a label, it is an image
// with that name. Animated, on the login page only, it floats slowly; never under reduced motion.
const props = defineProps<{
  /** The accessible name, when the mark stands alone; without it the mark is hidden from readers. */
  label?: string;
  animated?: boolean;
}>();

/** A prefix of its own for the ids of the gradients: several marks share a page. */
const id = useId();
</script>

<template>
  <svg
    :viewBox="MARK_VIEW_BOX"
    xmlns="http://www.w3.org/2000/svg"
    fill="none"
    class="nebula-mark aspect-[101/98] shrink-0 select-none"
    :class="{ 'nebula-mark-animated': props.animated }"
    :role="props.label ? 'img' : undefined"
    :aria-label="props.label"
    :aria-hidden="props.label ? undefined : 'true'"
    focusable="false"
  >
    <template v-for="(shape, index) in MARK_SHAPES" :key="index">
      <path v-if="shape.kind === 'path'" :d="shape.d" :fill="`url(#${id}-${index})`" />
      <circle v-else :cx="shape.cx" :cy="shape.cy" :r="shape.r" :fill="`url(#${id}-${index})`" />
    </template>
    <defs>
      <linearGradient
        v-for="(shape, index) in MARK_SHAPES"
        :id="`${id}-${index}`"
        :key="index"
        v-bind="shape.gradient"
        gradientUnits="userSpaceOnUse"
      >
        <stop style="stop-color: var(--logo-from)" />
        <stop offset="1" style="stop-color: var(--logo-to)" />
      </linearGradient>
    </defs>
  </svg>
</template>

<style scoped>
.nebula-mark-animated {
  animation: float 6s ease-in-out infinite;
}
@keyframes float {
  0%,
  100% {
    transform: translateY(0) rotate(0deg);
  }
  50% {
    transform: translateY(-4px) rotate(-1.5deg);
  }
}
</style>
