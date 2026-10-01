<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { Telescope } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";
import { useSessionStore } from "@/stores/session";

const session = useSessionStore();
const router = useRouter();
const password = ref("");
const error = ref("");
const pending = ref(false);

async function submit() {
  if (pending.value) return;
  pending.value = true;
  error.value = "";
  try {
    await session.login(password.value);
    password.value = "";
    await router.replace({ name: "overview" });
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : "Something went wrong. Try again.";
  } finally {
    pending.value = false;
  }
}
</script>

<template>
  <main class="flex min-h-dvh items-center justify-center px-4 py-10">
    <Card class="w-full max-w-sm">
      <CardHeader>
        <div class="mb-2 flex size-10 items-center justify-center rounded-full bg-primary text-primary-foreground">
          <Telescope aria-hidden="true" />
        </div>
        <CardTitle class="text-xl">Nebula Observatory</CardTitle>
        <CardDescription>Type the password of the Observatory to sign in.</CardDescription>
      </CardHeader>
      <CardContent>
        <form class="grid gap-4" @submit.prevent="submit">
          <div class="grid gap-2">
            <Label for="password">Password</Label>
            <Input
              id="password"
              v-model="password"
              type="password"
              name="password"
              autocomplete="current-password"
              required
              autofocus
              :aria-invalid="error ? 'true' : undefined"
              aria-describedby="login-error"
            />
          </div>
          <p id="login-error" class="min-h-5 text-sm text-destructive" role="alert" aria-live="polite">{{ error }}</p>
          <Button type="submit" class="w-full" :disabled="pending || password.length === 0">
            {{ pending ? "Signing in…" : "Sign in" }}
          </Button>
        </form>
      </CardContent>
    </Card>
  </main>
</template>
