<script setup lang="ts">
import { useId } from "vue";

// The mark of Nebula: a star in the middle of two orbits, in the colours of the nebula. Animated, the
// orbits turn slowly and the star breathes: on the login page only, never under reduced motion.
defineProps<{ animated?: boolean }>();
const id = useId();
</script>

<template>
  <svg viewBox="0 0 32 32" fill="none" aria-hidden="true" class="nebula-logo" :class="{ 'nebula-logo-animated': animated }">
    <defs>
      <linearGradient :id="`${id}-flow`" x1="3" y1="4" x2="29" y2="28" gradientUnits="userSpaceOnUse">
        <stop offset="0" style="stop-color: var(--nebula-from)" />
        <stop offset="0.55" style="stop-color: var(--nebula-via)" />
        <stop offset="1" style="stop-color: var(--nebula-to)" />
      </linearGradient>
      <radialGradient :id="`${id}-halo`" cx="16" cy="16" r="15" gradientUnits="userSpaceOnUse">
        <stop offset="0" style="stop-color: var(--nebula-via); stop-opacity: 0.45" />
        <stop offset="1" style="stop-color: var(--nebula-from); stop-opacity: 0" />
      </radialGradient>
    </defs>
    <circle cx="16" cy="16" r="15" :fill="`url(#${id}-halo)`" />
    <g class="nebula-logo-orbits">
      <ellipse cx="16" cy="16" rx="13.5" ry="5.2" transform="rotate(-32 16 16)" :stroke="`url(#${id}-flow)`" stroke-width="1.8" />
      <ellipse cx="16" cy="16" rx="13.5" ry="5.2" transform="rotate(38 16 16)" :stroke="`url(#${id}-flow)`" stroke-width="1.2" opacity="0.55" />
      <circle cx="26.6" cy="9.6" r="1.7" style="fill: var(--nebula-to)" />
    </g>
    <path
      class="nebula-logo-star"
      d="M16 8.5c.7 4.6 2 6.1 7.5 7.5-5.5 1.4-6.8 2.9-7.5 7.5-.7-4.6-2-6.1-7.5-7.5 5.5-1.4 6.8-2.9 7.5-7.5Z"
      :fill="`url(#${id}-flow)`"
    />
  </svg>
</template>

<style scoped>
.nebula-logo-orbits,
.nebula-logo-star {
  transform-origin: 16px 16px;
}
.nebula-logo-animated .nebula-logo-orbits {
  animation: orbit 24s linear infinite;
}
.nebula-logo-animated .nebula-logo-star {
  animation: breathe 4s ease-in-out infinite;
}
@keyframes orbit {
  to {
    transform: rotate(360deg);
  }
}
@keyframes breathe {
  0%,
  100% {
    transform: scale(1);
  }
  50% {
    transform: scale(1.12);
  }
}
</style>
