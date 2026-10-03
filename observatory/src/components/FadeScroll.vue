<script setup lang="ts">
import { computed, ref } from "vue";
import { useElementSize, useScroll } from "@vueuse/core";

// A box that scrolls, its edges fading out where content is left to scroll to: the top once scrolled
// down, the bottom until the end. Nothing fades when all of it shows.
const box = ref<HTMLElement | null>(null);
const content = ref<HTMLElement | null>(null);
const { arrivedState } = useScroll(box);
// Measured to know again whether it scrolls when the content changes size.
const { height: contentHeight } = useElementSize(content);
const { height: boxHeight } = useElementSize(box);
const FADE = "2.5rem";
const mask = computed(() => {
  const scrolls = contentHeight.value > boxHeight.value + 1;
  const top = scrolls && !arrivedState.top ? "transparent" : "black";
  const bottom = scrolls && !arrivedState.bottom ? "transparent" : "black";
  return `linear-gradient(to bottom, ${top}, black ${FADE}, black calc(100% - ${FADE}), ${bottom})`;
});
</script>

<template>
  <div ref="box" class="overflow-y-auto overscroll-contain" :style="{ maskImage: mask, WebkitMaskImage: mask }">
    <div ref="content">
      <slot />
    </div>
  </div>
</template>
