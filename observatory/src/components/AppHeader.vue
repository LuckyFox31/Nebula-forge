<script setup lang="ts">
import { ref } from "vue";
import { RouterLink, useRouter } from "vue-router";
import { Database, Eraser, History, LogOut, Telescope } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSessionStore } from "@/stores/session";

const session = useSessionStore();
const router = useRouter();
const pending = ref(false);
const error = ref("");

async function logout(everywhere: boolean) {
  if (everywhere && !window.confirm("Sign out every Device, this one included?")) return;
  pending.value = true;
  error.value = "";
  try {
    await session.logout(everywhere);
  } catch (caught) {
    // Already signed out, from another Device for instance: nothing more to do.
    if (!(caught instanceof ApiError && caught.status === 401)) {
      error.value = errorMessage(caught);
      pending.value = false;
      return;
    }
    session.closed();
  }
  pending.value = false;
  await router.replace({ name: "login" });
}
</script>

<template>
  <header class="border-b">
    <div class="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
      <RouterLink :to="{ name: 'overview' }" class="flex items-center gap-2 font-semibold">
        <Telescope class="size-5" aria-hidden="true" />
        <span>Observatory</span>
      </RouterLink>
      <div class="flex items-center gap-1">
        <Button as-child variant="ghost" size="sm">
          <RouterLink :to="{ name: 'volumes' }" active-class="bg-accent">
            <Database aria-hidden="true" />
            <span class="sr-only sm:not-sr-only">Volumes</span>
          </RouterLink>
        </Button>
        <Button as-child variant="ghost" size="sm">
          <RouterLink :to="{ name: 'clean' }" active-class="bg-accent">
            <Eraser aria-hidden="true" />
            <span class="sr-only sm:not-sr-only">Clean up</span>
          </RouterLink>
        </Button>
        <Button as-child variant="ghost" size="sm">
          <RouterLink :to="{ name: 'activity' }" active-class="bg-accent">
            <History aria-hidden="true" />
            <span class="sr-only sm:not-sr-only">Activity</span>
          </RouterLink>
        </Button>
        <Button variant="ghost" size="sm" :disabled="pending" @click="logout(true)">Sign out everywhere</Button>
        <Button variant="outline" size="sm" :disabled="pending" @click="logout(false)">
          <LogOut aria-hidden="true" />
          <span class="sr-only sm:not-sr-only">Sign out</span>
        </Button>
      </div>
    </div>
    <p v-if="error" class="px-4 pb-3 text-sm text-destructive" role="alert">{{ error }}</p>
  </header>
</template>
