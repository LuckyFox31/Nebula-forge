<script setup lang="ts">
import { computed, watch } from "vue";
import { RouterView, useRoute, useRouter } from "vue-router";
import AppShell from "@/components/shell/AppShell.vue";
import { Toaster } from "@/components/ui/sonner";
import { useSessionStore } from "@/stores/session";

const session = useSessionStore();
const route = useRoute();
const router = useRouter();
const framed = computed(() => session.loggedIn === true && !route.meta.public && !route.meta.fullscreen);

// Logged out while a page is open, from another Device for instance: back to the login page.
watch(
  () => session.loggedIn,
  (loggedIn) => {
    if (loggedIn === false && !route.meta.public) void router.replace({ name: "login" });
  },
);
</script>

<template>
  <AppShell v-if="framed" />
  <RouterView v-else />
  <!-- On a phone, above the tab bar of the frame. -->
  <Toaster rich-colors close-button position="bottom-right" :mobile-offset="framed ? { bottom: 'calc(env(safe-area-inset-bottom) + 84px)' } : undefined" />
</template>
