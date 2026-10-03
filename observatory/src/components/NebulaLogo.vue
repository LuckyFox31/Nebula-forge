<script setup lang="ts">
import large from "@/assets/logo-512.webp";
import small from "@/assets/logo-128.webp";

// The logo of Nebula, as the maintainer drew it, on a transparent background. Animated, on the login
// page only, it floats slowly; never under reduced motion. Decorative: the name of Nebula is always
// written beside it.
// sizes: how wide it shows, for the browser to pick the image that suffices.
withDefaults(defineProps<{ animated?: boolean; sizes?: string }>(), { sizes: "4rem" });
</script>

<template>
  <img
    :src="small"
    :srcset="`${small} 128w, ${large} 512w`"
    :sizes="sizes"
    alt=""
    aria-hidden="true"
    draggable="false"
    class="nebula-logo object-contain select-none"
    :class="{ 'nebula-logo-animated': animated }"
  />
</template>

<style scoped>
.nebula-logo-animated {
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
