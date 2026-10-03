<script setup lang="ts">
// A field of stars drawn at random: each of its own size and brightness, fading out and back in at
// its own pace. Under reduced motion they stay lit, still. Their colour is --stars.
const props = withDefaults(defineProps<{ count?: number }>(), { count: 140 });

const stars = Array.from({ length: props.count }, () => {
  const size = Math.random() < 0.85 ? 1 + Math.random() * 1.2 : 2 + Math.random() * 1.6;
  return {
    left: `${Math.random() * 100}%`,
    top: `${Math.random() * 100}%`,
    size: `${size.toFixed(2)}px`,
    // Negative delays: each star starts somewhere in its own cycle.
    duration: `${(3 + Math.random() * 7).toFixed(2)}s`,
    delay: `${(-Math.random() * 10).toFixed(2)}s`,
    brightness: (0.45 + Math.random() * 0.55).toFixed(2),
  };
});
</script>

<template>
  <div class="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
    <span
      v-for="(star, index) in stars"
      :key="index"
      class="star"
      :style="{
        left: star.left,
        top: star.top,
        width: star.size,
        height: star.size,
        animationDuration: star.duration,
        animationDelay: star.delay,
        '--brightness': star.brightness,
      }"
    />
  </div>
</template>

<style scoped>
.star {
  position: absolute;
  border-radius: 9999px;
  background: var(--stars);
  opacity: var(--brightness);
  animation-name: twinkle;
  animation-timing-function: ease-in-out;
  animation-iteration-count: infinite;
}
@keyframes twinkle {
  0%,
  100% {
    opacity: var(--brightness);
  }
  50% {
    opacity: 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .star {
    animation: none;
  }
}
</style>
