<script setup lang="ts">
import { DOTS, MARK, SPARKLES } from "@/assets/logo";

// The logo of Nebula: the galaxy alone, or with its dust (full) where it shows large. Animated, on the
// login page only, the galaxy floats and its dust twinkles; never under reduced motion. Its colour is
// --logo, that of the theme.
defineProps<{ full?: boolean; animated?: boolean }>();
</script>

<template>
  <svg viewBox="0 0 64 64" aria-hidden="true" class="nebula-logo" :class="{ 'nebula-logo-animated': animated }">
    <g v-if="full" class="nebula-logo-dust">
      <path :d="SPARKLES" />
      <circle v-for="([x, y, r], index) in DOTS" :key="index" :cx="x" :cy="y" :r="r" :class="`twinkle-${index % 3}`" />
    </g>
    <path class="nebula-logo-galaxy" :d="MARK" />
  </svg>
</template>

<style scoped>
.nebula-logo {
  fill: var(--logo);
  overflow: visible;
}
.nebula-logo-animated .nebula-logo-galaxy {
  animation: float 6s ease-in-out infinite;
}
.nebula-logo-animated .nebula-logo-dust path {
  animation: twinkle 4s ease-in-out infinite;
}
.nebula-logo-animated .twinkle-0 {
  animation: twinkle 3s ease-in-out infinite;
}
.nebula-logo-animated .twinkle-1 {
  animation: twinkle 4s ease-in-out 1s infinite;
}
.nebula-logo-animated .twinkle-2 {
  animation: twinkle 5s ease-in-out 2s infinite;
}
@keyframes float {
  0%,
  100% {
    transform: translateY(0);
  }
  50% {
    transform: translateY(-1.2px);
  }
}
@keyframes twinkle {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.35;
  }
}
</style>
