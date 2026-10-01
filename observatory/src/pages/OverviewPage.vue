<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { LogOut, Telescope } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError } from "@/lib/api";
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
      error.value = caught instanceof ApiError ? caught.message : "Something went wrong. Try again.";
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
  <div class="mx-auto flex min-h-dvh w-full max-w-5xl flex-col">
    <header class="flex items-center justify-between gap-2 border-b px-4 py-3">
      <div class="flex items-center gap-2 font-semibold">
        <Telescope class="size-5" aria-hidden="true" />
        <span>Observatory</span>
      </div>
      <div class="flex items-center gap-1">
        <Button variant="ghost" size="sm" :disabled="pending" @click="logout(true)">Sign out everywhere</Button>
        <Button variant="outline" size="sm" :disabled="pending" @click="logout(false)">
          <LogOut aria-hidden="true" />
          Sign out
        </Button>
      </div>
    </header>

    <main class="flex flex-1 flex-col gap-4 px-4 py-6">
      <h1 class="text-2xl font-semibold tracking-tight">Overview</h1>
      <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>
      <Card class="border-dashed shadow-none">
        <CardHeader>
          <CardTitle>Nothing to observe yet</CardTitle>
          <CardDescription>The metrics of the server and the cards of your Protos will show here.</CardDescription>
        </CardHeader>
      </Card>
    </main>
  </div>
</template>
