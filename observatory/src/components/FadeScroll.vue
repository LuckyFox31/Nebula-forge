<script setup lang="ts">
import { computed, ref } from "vue";
import { useElementSize, useScroll } from "@vueuse/core";

// A box that scrolls, its edges fading out where content is left to scroll to: the top once scrolled
// down, the bottom until the end (or, across, the start and the end). Nothing fades when all of it shows.
const props = withDefaults(defineProps<{ axis?: "x" | "y" }>(), { axis: "y" });
const box = ref<HTMLElement | null>(null);
const content = ref<HTMLElement | null>(null);
const { arrivedState } = useScroll(box);
// Measured to know again whether it scrolls when the content changes size.
const { width: contentWidth, height: contentHeight } = useElementSize(content);
const { width: boxWidth, height: boxHeight } = useElementSize(box);
const FADE = "2.5rem";
const mask = computed(() => {
  const across = props.axis === "x";
  const scrolls = across ? contentWidth.value > boxWidth.value + 1 : contentHeight.value > boxHeight.value + 1;
  const start = scrolls && !(across ? arrivedState.left : arrivedState.top) ? "transparent" : "black";
  const end = scrolls && !(across ? arrivedState.right : arrivedState.bottom) ? "transparent" : "black";
  return `linear-gradient(to ${across ? "right" : "bottom"}, ${start}, black ${FADE}, black calc(100% - ${FADE}), ${end})`;
});
</script>

<template>
  <div
    ref="box"
    :class="axis === 'x' ? 'overflow-x-auto overscroll-x-contain' : 'overflow-y-auto overscroll-contain'"
    :style="{ maskImage: mask, WebkitMaskImage: mask }"
  >
    <div ref="content" :class="{ 'w-fit min-w-full': axis === 'x' }">
      <slot />
    </div>
  </div>
</template>
