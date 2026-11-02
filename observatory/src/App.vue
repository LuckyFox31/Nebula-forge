<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { RouterView, useRoute, useRouter } from "vue-router";
import AppShell from "@/components/shell/AppShell.vue";
import { Toaster } from "@/components/ui/sonner";
import { useSessionStore } from "@/stores/session";

const session = useSessionStore();
const route = useRoute();
const router = useRouter();
const framed = computed(() => session.loggedIn === true && !route.meta.public && !route.meta.fullscreen);

// Signed in, the login page fades out and the frame in, over the end of the warp of the stars; between any
// other pages, nothing fades here (the frame has its own transition between its pages).
const opening = ref(false);
router.beforeEach((to, from) => {
  opening.value = from.name === "login" && to.name !== "login";
});

// Logged out while a page is open, from another Device for instance: back to the login page.
watch(
  () => session.loggedIn,
  (loggedIn) => {
    if (loggedIn === false && !route.meta.public) void router.replace({ name: "login" });
  },
);
</script>

<template>
  <!-- Each side in an element of its own: the frame has no single element at its root, and a Transition
       only sees an element leave. -->
  <Transition :name="opening ? 'dome' : 'none'" mode="out-in">
    <div v-if="framed" key="frame"><AppShell /></div>
    <div v-else key="page"><RouterView /></div>
  </Transition>
  <!-- On a phone, above the tab bar of the frame. -->
  <Toaster rich-colors close-button position="bottom-right" :mobile-offset="framed ? { bottom: 'calc(env(safe-area-inset-bottom) + 84px)' } : undefined" />
</template>

<style>
/* The fade from the login page to the frame: DOME_FADE_MS of lib/login-sky.ts. */
.dome-leave-active,
.dome-enter-active {
  transition: opacity 450ms ease;
}
.dome-leave-to,
.dome-enter-from {
  opacity: 0;
}
@media (prefers-reduced-motion: reduce) {
  .dome-leave-active,
  .dome-enter-active {
    transition: none;
  }
}
</style>
