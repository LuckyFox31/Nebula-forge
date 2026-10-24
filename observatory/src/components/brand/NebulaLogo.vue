<script setup lang="ts">
import { useId } from "vue";
import { LOGO_VIEW_BOX, MARK_SHAPES, WORDMARK_GRADIENT, WORDMARK_PATH } from "./shapes";

// The full logo of Nebula, the mark then the word, drawn inline from the maintainer's SVG: sharp at
// every size, its gradient that of the theme (--logo-from to --logo-to), the word drawn rather than
// typed (no font needed). Its height follows its width (class w-40, h-10 w-auto…).
//
// It is an image named "Nebula" (the brand, never translated); decorative, when the name is written
// beside it anyway.
const props = defineProps<{ decorative?: boolean }>();

/** A prefix of its own for the ids of the gradients: several logos may share a page. */
const id = useId();
</script>

<template>
  <svg
    :viewBox="LOGO_VIEW_BOX"
    xmlns="http://www.w3.org/2000/svg"
    fill="none"
    class="aspect-[469/185] shrink-0 select-none"
    :role="props.decorative ? undefined : 'img'"
    :aria-label="props.decorative ? undefined : 'Nebula'"
    :aria-hidden="props.decorative ? 'true' : undefined"
    focusable="false"
  >
    <template v-for="(shape, index) in MARK_SHAPES" :key="index">
      <path v-if="shape.kind === 'path'" :d="shape.d" :fill="`url(#${id}-${index})`" />
      <circle v-else :cx="shape.cx" :cy="shape.cy" :r="shape.r" :fill="`url(#${id}-${index})`" />
    </template>
    <path :d="WORDMARK_PATH" :fill="`url(#${id}-word)`" />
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
      <linearGradient :id="`${id}-word`" v-bind="WORDMARK_GRADIENT" gradientUnits="userSpaceOnUse">
        <stop style="stop-color: var(--logo-from)" />
        <stop offset="1" style="stop-color: var(--logo-to)" />
      </linearGradient>
    </defs>
  </svg>
</template>
