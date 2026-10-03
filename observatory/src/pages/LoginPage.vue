<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { LoaderCircle } from "@lucide/vue";
import NebulaLogo from "@/components/NebulaLogo.vue";
import StarField from "@/components/StarField.vue";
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
    <!-- The nebula: three clouds of colour drifting slowly under the stars. -->
    <div class="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
      <div class="cloud cloud-1" />
      <div class="cloud cloud-2" />
      <div class="cloud cloud-3" />
    </div>
    <StarField />
    <div class="login-text absolute top-4 right-4 flex items-center gap-1">
      <LanguageMenu />
      <ThemeMenu />
    </div>

    <div class="relative grid w-full max-w-sm gap-7">
      <div class="grid justify-items-center gap-4 text-center">
        <div class="login-halo relative grid place-items-center">
          <NebulaLogo animated sizes="11rem" class="relative size-44" />
        </div>
        <div class="grid gap-1.5">
          <h1 class="login-text text-3xl font-semibold tracking-tight">{{ t("login.title") }}</h1>
          <p class="login-muted text-sm">{{ t("login.description") }}</p>
        </div>
      </div>
      <form class="login-card grid gap-4 rounded-2xl border p-6 backdrop-blur-md" @submit.prevent="submit">
        <div class="grid gap-2">
          <Label for="password" class="login-text">{{ t("login.password") }}</Label>
          <Input
            id="password"
            v-model="password"
            type="password"
            name="password"
            autocomplete="current-password"
            required
            autofocus
            class="login-input h-10"
            :aria-invalid="error ? 'true' : undefined"
            :aria-describedby="error ? 'login-error' : undefined"
          />
        </div>
        <p v-if="error" id="login-error" class="login-error -mt-1 text-sm" role="alert">{{ error }}</p>
        <Button type="submit" class="login-button h-10 w-full" :disabled="pending || password.length === 0">
          <LoaderCircle v-if="pending" class="animate-spin" />
          {{ pending ? t("login.signingIn") : t("login.signIn") }}
        </Button>
      </form>
    </div>
  </main>
</template>

<style scoped>
/*
 * Around the colours of the logo, a deep violet: a pale lavender sky in the light theme, a violet
 * night in the dark one, with a halo behind the logo so that its violet reads on it.
 */
.login {
  --login-violet: #671bc1;
  --login-bg: oklch(0.975 0.015 300);
  --login-cloud-1: oklch(0.82 0.12 300 / 0.55);
  --login-cloud-2: oklch(0.85 0.1 340 / 0.45);
  --login-cloud-3: oklch(0.88 0.06 280 / 0.5);
  --login-halo: oklch(1 0 0 / 0.7);
  --login-text: oklch(0.24 0.08 295);
  --login-muted: oklch(0.45 0.06 295);
  --login-card: oklch(1 0 0 / 0.7);
  --login-border: oklch(0.55 0.15 295 / 0.18);
  --login-input: oklch(1 0 0 / 0.85);
  --login-error: oklch(0.52 0.2 25);
  --stars: oklch(0.5 0.2 295 / 0.55);
  background: var(--login-bg);
  color: var(--login-text);
}
.dark .login {
  --login-bg: oklch(0.15 0.05 295);
  --login-cloud-1: oklch(0.45 0.22 295 / 0.45);
  --login-cloud-2: oklch(0.5 0.22 330 / 0.28);
  --login-cloud-3: oklch(0.4 0.16 275 / 0.35);
  --login-halo: oklch(0.72 0.16 300 / 0.45);
  --login-text: oklch(0.97 0.01 300);
  --login-muted: oklch(0.8 0.04 300);
  --login-card: oklch(0.22 0.05 295 / 0.6);
  --login-border: oklch(1 0 0 / 0.1);
  --login-input: oklch(1 0 0 / 0.07);
  --login-error: oklch(0.8 0.12 25);
  --stars: oklch(0.98 0.02 300);
}
.cloud {
  position: absolute;
  border-radius: 9999px;
  filter: blur(40px);
  will-change: transform, opacity;
}
.cloud-1 {
  left: -6%;
  top: 4%;
  width: 62vw;
  height: 50vh;
  background: radial-gradient(closest-side, var(--login-cloud-1), transparent);
  animation: drift-1 32s ease-in-out infinite alternate;
}
.cloud-2 {
  right: -8%;
  bottom: 0;
  width: 56vw;
  height: 52vh;
  background: radial-gradient(closest-side, var(--login-cloud-2), transparent);
  animation: drift-2 40s ease-in-out infinite alternate;
}
.cloud-3 {
  right: 6%;
  top: -8%;
  width: 60vw;
  height: 46vh;
  background: radial-gradient(closest-side, var(--login-cloud-3), transparent);
  animation: drift-3 24s ease-in-out infinite alternate;
}
@keyframes drift-1 {
  from {
    transform: translate(0, 0) scale(1) rotate(0deg);
    opacity: 0.8;
  }
  to {
    transform: translate(9vw, 6vh) scale(1.18) rotate(8deg);
    opacity: 1;
  }
}
@keyframes drift-2 {
  from {
    transform: translate(0, 0) scale(1.1) rotate(0deg);
    opacity: 1;
  }
  to {
    transform: translate(-10vw, -7vh) scale(0.92) rotate(-10deg);
    opacity: 0.7;
  }
}
@keyframes drift-3 {
  from {
    transform: translate(0, 0) scale(0.95);
    opacity: 0.6;
  }
  to {
    transform: translate(-7vw, 9vh) scale(1.15);
    opacity: 1;
  }
}
/*
 * A soft light behind the logo, so that its violet stands out: an ellipse along the tilt of the
 * galaxy, blurred until it melts into the sky.
 */
.login-halo::before {
  content: "";
  position: absolute;
  inset: 8% -22%;
  border-radius: 9999px;
  background: radial-gradient(closest-side, var(--login-halo), transparent);
  filter: blur(28px);
  transform: rotate(-32deg);
}
.login-text {
  color: var(--login-text);
}
.login-muted {
  color: var(--login-muted);
}
.login-card {
  background: var(--login-card);
  border-color: var(--login-border);
  box-shadow: 0 24px 60px -24px oklch(0.35 0.2 295 / 0.45);
}
.login-input {
  background: var(--login-input);
  border-color: var(--login-border);
  color: var(--login-text);
}
.login-input:focus-visible {
  border-color: var(--login-violet);
  box-shadow: 0 0 0 3px oklch(0.55 0.22 295 / 0.3);
}
.login-error {
  color: var(--login-error);
}
.login-button {
  background: var(--login-violet);
  color: white;
}
.login-button:hover:not(:disabled) {
  background: oklch(0.5 0.24 295);
}
</style>
