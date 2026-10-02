<script setup lang="ts">
import { watch } from "vue";
import { RouterView, useRoute, useRouter } from "vue-router";
import { useSessionStore } from "@/stores/session";

const session = useSessionStore();
const route = useRoute();
const router = useRouter();

// Logged out while a page is open, from another Device for instance: back to the login page.
watch(
  () => session.loggedIn,
  (loggedIn) => {
    if (loggedIn === false && !route.meta.public) void router.replace({ name: "login" });
  },
);
</script>

<template>
  <RouterView />
</template>
