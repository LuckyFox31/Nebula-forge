<script setup lang="ts">
import { computed } from "vue";

// The tile of a Proto in the lists of Equinox: its initial on a gradient of the sky of Nebula, the same
// for a Proto on every Device (chosen from its name), muted while it is stopped. Decorative: its name is
// always written beside it.
const props = defineProps<{ name: string; stopped?: boolean }>();

/** The gradients of the mockup, with the colour of the initial each one keeps legible. */
const GRADIENTS = [
  { background: "linear-gradient(135deg,#6A5AE0,#2F2785)", color: "#FFFFFF" },
  { background: "linear-gradient(135deg,#A99BF5,#4A3DB8)", color: "#FFFFFF" },
  { background: "linear-gradient(135deg,#EDEAFF,#8C7DF5)", color: "#14112E" },
  { background: "linear-gradient(135deg,#8C7DF5,#14112E)", color: "#FFFFFF" },
];

const look = computed(() => {
  let hash = 0;
  for (const char of props.name) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return GRADIENTS[hash % GRADIENTS.length]!;
});
</script>

<template>
  <span
    class="grid shrink-0 place-items-center font-display leading-none font-semibold uppercase"
    :class="props.stopped ? 'bg-nav-on text-mute' : ''"
    :style="props.stopped ? undefined : look"
    aria-hidden="true"
  >
    {{ props.name.charAt(0) }}
  </span>
</template>
