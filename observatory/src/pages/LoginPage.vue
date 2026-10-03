<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { LoaderCircle } from "@lucide/vue";
import NebulaLogo from "@/components/NebulaLogo.vue";
import LanguageMenu from "@/components/shell/LanguageMenu.vue";
import ThemeMenu from "@/components/shell/ThemeMenu.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { errorMessage } from "@/lib/api";
import { useSessionStore } from "@/stores/session";

// The login page, over the whole screen: the animated logo on a field of stars. verify.yml opens it
// and types the password in input#password (autocomplete current-password).
const { t } = useI18n();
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
    error.value = errorMessage(caught);
  } finally {
    pending.value = false;
  }
}
</script>

<template>
  <main class="login relative flex min-h-dvh items-center justify-center overflow-hidden px-4 py-10">
    <div class="starfield animate-twinkle pointer-events-none absolute inset-0" aria-hidden="true" />
    <div class="login-nebula pointer-events-none absolute inset-0" aria-hidden="true" />
    <div class="absolute top-4 right-4 flex items-center gap-1 text-white">
      <LanguageMenu />
      <ThemeMenu />
    </div>

    <div class="relative grid w-full max-w-sm gap-6">
      <div class="grid justify-items-center gap-3 text-center">
        <NebulaLogo full animated class="size-40 drop-shadow-[0_0_28px_var(--glow)]" />
        <div class="grid gap-1">
          <h1 class="text-3xl font-semibold tracking-tight text-white">{{ t("login.title") }}</h1>
          <p class="text-sm text-white/70">{{ t("login.description") }}</p>
        </div>
      </div>
      <form class="grid gap-4 rounded-2xl border border-white/10 bg-white/5 p-6 shadow-2xl backdrop-blur-md" @submit.prevent="submit">
        <div class="grid gap-2">
          <Label for="password" class="text-white/90">{{ t("login.password") }}</Label>
          <Input
            id="password"
            v-model="password"
            type="password"
            name="password"
            autocomplete="current-password"
            required
            autofocus
            class="border-white/15 bg-white/10 text-white placeholder:text-white/40"
            :aria-invalid="error ? 'true' : undefined"
            aria-describedby="login-error"
          />
        </div>
        <p id="login-error" class="min-h-5 text-sm text-red-300" role="alert" aria-live="polite">{{ error }}</p>
        <Button type="submit" class="nebula-gradient w-full text-white hover:opacity-90" :disabled="pending || password.length === 0">
          <LoaderCircle v-if="pending" class="animate-spin" />
          {{ pending ? t("login.signingIn") : t("login.signIn") }}
        </Button>
      </form>
    </div>
  </main>
</template>

<style scoped>
/* Deep space in both themes: the login page is the one place of the stronger effect. */
.login {
  background: oklch(0.13 0.04 282);
  --stars: oklch(1 0 0 / 0.75);
  --logo: oklch(0.74 0.17 292);
}
.login-nebula {
  background:
    radial-gradient(40% 35% at 30% 30%, oklch(0.55 0.24 292 / 0.35), transparent 70%),
    radial-gradient(35% 30% at 72% 68%, oklch(0.72 0.14 205 / 0.25), transparent 70%),
    radial-gradient(50% 40% at 60% 20%, oklch(0.5 0.2 265 / 0.2), transparent 70%);
}
</style>
