<script setup lang="ts">
// The label of Equinox: Geist Mono, 11 px, in capitals, spaced, muted (the utility eq-label of
// style.css). Column heads, the number of a section, the captions of the sky, the terms of a list of
// facts. A span by default; as="dt", "h2" or "th" when the label is that element. Its text is
// written in ordinary case and translated: the capitals are only drawn, so readers say words.
withDefaults(defineProps<{ as?: string }>(), { as: "span" });
</script>

<template>
  <component :is="as" class="eq-label">
    <slot />
  </component>
</template>
