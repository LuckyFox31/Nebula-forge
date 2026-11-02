<script setup lang="ts">
import { reactive } from "vue";
import { useEventListener, usePreferredReducedMotion } from "@vueuse/core";
import { loginStars, parallaxOffset, SHOOTING_STARS } from "@/lib/login-sky";

// The sky behind the login page: four clouds of colour drifting slowly, stars twinkling, shooting
// stars crossing it one after another, and both layers following the pointer a little (parallax), the clouds more
// than the stars, as if nearer. When the dome opens (warp), the stars streak away from the middle
// of the screen and the clouds swell and fade.
//
// All of it is decoration, hidden from screen readers. A Device that asks for less motion gets a
// still sky: no drift, no twinkle, no shooting stars, no parallax, and the page skips the warp.
const props = defineProps<{
  /** Whether the dome is opening, after a successful sign-in. */
  warp?: boolean;
}>();

const stars = loginStars();
const reducedMotion = usePreferredReducedMotion();

/** The offsets of the two layers, in pixels, following the pointer. */
const offsets = reactive({ clouds: { x: 0, y: 0 }, stars: { x: 0, y: 0 } });

// One update per frame at most, whatever the pointer's pace; never under reduced motion, nor on a
// touch screen, where a finger moving is not a gaze moving.
let frame = 0;
useEventListener(window, "pointermove", (event: PointerEvent) => {
  if (reducedMotion.value === "reduce" || event.pointerType === "touch" || frame) return;
  const pointer = { x: event.clientX, y: event.clientY };
  frame = requestAnimationFrame(() => {
    frame = 0;
    const screen = { width: window.innerWidth, height: window.innerHeight };
    offsets.clouds = parallaxOffset("clouds", pointer, screen);
    offsets.stars = parallaxOffset("stars", pointer, screen);
  });
});

/** The translation of a layer, as a style. */
function shift(offset: { x: number; y: number }) {
  return { transform: `translate(${offset.x.toFixed(1)}px, ${offset.y.toFixed(1)}px)` };
}
</script>

<template>
  <div class="login-sky pointer-events-none absolute inset-0 overflow-hidden" :class="{ warp: props.warp }" aria-hidden="true">
    <div class="sky-layer sky-clouds" :style="shift(offsets.clouds)">
      <span class="cloud cloud-a" />
      <span class="cloud cloud-b" />
      <span class="cloud cloud-c" />
      <span class="cloud cloud-d" />
    </div>
    <div class="sky-layer" :style="shift(offsets.stars)">
      <!-- Each star is turned towards where it streaks during the warp; its dot twinkles. -->
      <span
        v-for="(star, index) in stars"
        :key="index"
        class="star"
        :style="{
          left: `${star.x.toFixed(2)}%`,
          top: `${star.y.toFixed(2)}%`,
          transform: `rotate(${star.angle.toFixed(1)}deg)`,
          opacity: star.brightness.toFixed(2),
        }"
      >
        <i
          :style="{
            width: `${star.size.toFixed(2)}px`,
            height: `${star.size.toFixed(2)}px`,
            marginTop: `${(-star.size / 2).toFixed(2)}px`,
            animationDuration: `${star.duration.toFixed(2)}s`,
            animationDelay: `${star.delay.toFixed(2)}s`,
          }"
        />
      </span>
      <span
        v-for="(shooting, index) in SHOOTING_STARS"
        :key="`shooting-${index}`"
        class="shooting-star"
        :style="{
          left: `${shooting.x}%`,
          top: `${shooting.y}%`,
          '--angle': `${shooting.angle}deg`,
          animationDuration: `${shooting.every}s`,
          animationDelay: `${shooting.delay}s`,
        }"
      />
    </div>
  </div>
</template>

<style scoped>
/*
 * The colours of the sky, the mockup's: a pale lavender in the light theme, a deep indigo night in
 * the dark one. Decoration only: the text of the page reads on its card and its tokens.
 */
.login-sky {
  --sky-cloud-1: rgb(169 155 245 / 0.5);
  --sky-cloud-2: rgb(201 193 255 / 0.6);
  --sky-cloud-3: rgb(214 190 245 / 0.45);
  --sky-cloud-4: rgb(140 125 245 / 0.3);
  --sky-star: #3a2fa6;
}
.dark .login-sky {
  --sky-cloud-1: rgb(74 61 184 / 0.55);
  --sky-cloud-2: rgb(140 125 245 / 0.32);
  --sky-cloud-3: rgb(122 63 184 / 0.28);
  --sky-cloud-4: rgb(47 39 133 / 0.6);
  --sky-star: #f3f1ff;
}
/* A little larger than the screen, so that the parallax never shows an edge. */
.sky-layer {
  position: absolute;
  inset: -60px;
  transition: transform 0.6s cubic-bezier(0.2, 0.7, 0.2, 1);
}
.cloud {
  position: absolute;
  border-radius: 50%;
  filter: blur(60px);
}
.cloud-a {
  left: 4%;
  top: 8%;
  width: 52vw;
  height: 46vh;
  background: radial-gradient(closest-side, var(--sky-cloud-1), transparent);
  animation: drift-a 28s ease-in-out infinite alternate;
}
.cloud-b {
  right: 2%;
  top: 30%;
  width: 46vw;
  height: 52vh;
  background: radial-gradient(closest-side, var(--sky-cloud-2), transparent);
  animation: drift-b 34s ease-in-out infinite alternate;
}
.cloud-c {
  left: 30%;
  bottom: -6%;
  width: 50vw;
  height: 40vh;
  background: radial-gradient(closest-side, var(--sky-cloud-3), transparent);
  animation: drift-c 24s ease-in-out infinite alternate;
}
.cloud-d {
  left: 38%;
  top: 24%;
  width: 24vw;
  height: 30vh;
  background: radial-gradient(closest-side, var(--sky-cloud-4), transparent);
  animation: drift-a 20s ease-in-out infinite alternate-reverse;
}
@keyframes drift-a {
  to {
    transform: translate(6vw, 4vh) scale(1.15) rotate(8deg);
  }
}
@keyframes drift-b {
  to {
    transform: translate(-7vw, -5vh) scale(0.9) rotate(-10deg);
  }
}
@keyframes drift-c {
  to {
    transform: translate(-4vw, -6vh) scale(1.2);
  }
}
.star {
  position: absolute;
  width: 0;
  height: 0;
}
.star i {
  display: block;
  border-radius: 50%;
  background: var(--sky-star);
  transform-origin: 0 50%;
  animation-name: twinkle;
  animation-timing-function: ease-in-out;
  animation-iteration-count: infinite;
  animation-direction: alternate;
}
@keyframes twinkle {
  from {
    opacity: 0.2;
  }
  to {
    opacity: 1;
  }
}
/* The shooting stars, each on its own cycle (lib/login-sky.ts): a streak, then the sky until the next one. */
.shooting-star {
  position: absolute;
  width: 120px;
  height: 2px;
  border-radius: 2px;
  background: linear-gradient(90deg, var(--sky-star), transparent);
  transform: rotate(var(--angle));
  opacity: 0;
  animation-name: shoot;
  animation-timing-function: ease-in;
  animation-iteration-count: infinite;
}
@keyframes shoot {
  0% {
    opacity: 0;
    transform: rotate(var(--angle)) translateX(0);
  }
  2% {
    opacity: 1;
  }
  8% {
    opacity: 0;
    transform: rotate(var(--angle)) translateX(-360px);
  }
  100% {
    opacity: 0;
  }
}
/* The warp: each star streaks along its own direction, the clouds swell and fade. */
.warp .star i {
  animation: warp 1.05s cubic-bezier(0.55, 0, 0.9, 0.35) forwards;
}
@keyframes warp {
  0% {
    transform: translateX(0) scaleX(1);
    opacity: 1;
  }
  100% {
    transform: translateX(75vmax) scaleX(70);
    opacity: 0;
  }
}
.warp .sky-clouds {
  transform: scale(1.7) !important;
  opacity: 0.4;
  transition:
    transform 1.1s cubic-bezier(0.55, 0, 0.9, 0.35),
    opacity 1.1s;
}
@media (prefers-reduced-motion: reduce) {
  .login-sky *,
  .login-sky {
    animation: none !important;
    transition: none !important;
  }
}
</style>
