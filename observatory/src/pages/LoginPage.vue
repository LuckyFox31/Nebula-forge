<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { usePreferredReducedMotion } from "@vueuse/core";
import { ArrowRight, Eye, EyeOff, LoaderCircle } from "@lucide/vue";
import NebulaLogo from "@/components/brand/NebulaLogo.vue";
import NebulaMark from "@/components/brand/NebulaMark.vue";
import LoginSky from "@/components/login/LoginSky.vue";
import LanguageMenu from "@/components/shell/LanguageMenu.vue";
import ThemeMenu from "@/components/shell/ThemeMenu.vue";
import { ApiError, errorMessage } from "@/lib/api";
import { heldReturnPath } from "@/lib/github-return";
import { DOME_FADE_MS, SHAKE_MS, WARP_MS } from "@/lib/login-sky";
import { useSessionStore } from "@/stores/session";

// The login page of Equinox, over the whole screen: "Open the dome.", the mark of Nebula floating in
// its halo, a sky that drifts and twinkles behind a card of frosted glass. A wrong password shakes
// the card and says so (role alert, read by screen readers); a right one opens the dome, a short
// warp of the stars, then the overview, fading in over its last streaks, with no screen in between. Language and theme are set from
// its top bar, before signing in. Under reduced motion nothing moves and the overview opens at once.
//
// verify.yml opens /login and waits for input#password, whose autocomplete is current-password:
// keep both.
const { t } = useI18n();
const session = useSessionStore();
const router = useRouter();
const reducedMotion = usePreferredReducedMotion();

const password = ref("");
const error = ref("");
const pending = ref(false);
/** Whether the password shows in clear, to check it on a phone. */
const shown = ref(false);
/** Whether the card shakes, for a moment after a wrong password. */
const shaking = ref(false);
/** Whether the dome opens: signed in, the stars streak before the overview. */
const warping = ref(false);
const field = ref<HTMLInputElement | null>(null);

let timer: ReturnType<typeof setTimeout> | undefined;
onBeforeUnmount(() => clearTimeout(timer));

/** Waits the given time, unless the Device asks for less motion. */
function pause(ms: number) {
  if (reducedMotion.value === "reduce") return Promise.resolve();
  return new Promise<void>((resolve) => {
    timer = setTimeout(resolve, ms);
  });
}

async function submit() {
  if (pending.value || warping.value || password.value.length === 0) return;
  pending.value = true;
  error.value = "";
  try {
    await session.login(password.value);
    password.value = "";
    warping.value = reducedMotion.value !== "reduce";
    // The overview fades in over the end of the warp (App.vue), rather than cutting it.
    await pause(WARP_MS - DOME_FADE_MS);
    // GitHub came back while this Device was signed out: the page it leads to tells what becomes of it.
    await router.replace(heldReturnPath() ?? { name: "overview" });
  } catch (caught) {
    warping.value = false;
    refuse(caught);
  } finally {
    pending.value = false;
  }
}

/**
 * Says why the sign-in failed: a wrong password in the words of the page, anything else (too many
 * tries, no answer) as the Observatory tells it. The card shakes, and the password stays selected,
 * so that typing again replaces it while the eye can show what was typed.
 */
async function refuse(caught: unknown) {
  error.value =
    caught instanceof ApiError && caught.status === 401 ? t("login.wrongPassword") : errorMessage(caught);
  if (reducedMotion.value !== "reduce") {
    shaking.value = false;
    await nextTick();
    shaking.value = true;
    clearTimeout(timer);
    timer = setTimeout(() => (shaking.value = false), SHAKE_MS);
  }
  await nextTick();
  field.value?.focus();
  field.value?.select();
}

/** Typing again clears the error of the previous try. */
function typed() {
  if (error.value) error.value = "";
}
</script>

<template>
  <main class="login relative isolate min-h-dvh overflow-hidden text-ink" :class="{ warp: warping }">
    <LoginSky :warp="warping" />

    <header class="relative z-10 flex items-center gap-2 px-4 py-3.5 sm:px-6 sm:py-5">
      <NebulaLogo class="w-24" />
      <div class="login-chips ml-auto flex items-center gap-2">
        <LanguageMenu />
        <ThemeMenu />
      </div>
    </header>

    <div class="login-center relative z-[2] flex flex-col items-center justify-center gap-5 px-4 pt-6 pb-28 sm:gap-7">
      <!-- The mark of Nebula in its orbit, a halo of the accent behind it. -->
      <div class="login-orbit relative grid size-60 place-items-center sm:size-[300px]" aria-hidden="true">
        <span class="login-halo absolute inset-[18%] rounded-full" />
        <NebulaMark animated class="relative w-36 sm:w-[180px]" />
      </div>

      <div class="flex flex-col items-center gap-3 text-center">
        <span class="eq-label">{{ t("login.eyebrow") }}</span>
        <h1 class="font-display text-4xl leading-none font-semibold tracking-[-0.035em] sm:text-[44px]">
          {{ t("login.title") }}
        </h1>
        <p class="text-[15px] text-mute">{{ t("login.description") }}</p>
      </div>

      <form
        class="login-card flex w-full max-w-[380px] flex-col gap-3.5 rounded-[24px] p-[22px]"
        :class="{ shake: shaking }"
        @submit.prevent="submit"
      >
        <label for="password" class="eq-label">{{ t("login.password") }}</label>
        <div class="login-field flex h-[54px] items-center gap-2 rounded-[14px] pr-1.5 pl-4">
          <input
            id="password"
            ref="field"
            v-model="password"
            :type="shown ? 'text' : 'password'"
            name="password"
            autocomplete="current-password"
            autocapitalize="off"
            spellcheck="false"
            required
            autofocus
            class="h-full min-w-0 flex-1 bg-transparent font-mono text-lg font-medium tracking-[0.18em] text-ink outline-none"
            :aria-invalid="error ? 'true' : undefined"
            aria-describedby="login-error"
            :disabled="warping"
            @input="typed"
          />
          <button
            type="button"
            class="grid size-11 shrink-0 place-items-center rounded-md text-faint transition-colors hover:text-ink focus-visible:outline-2 focus-visible:outline-highlight"
            :aria-label="shown ? t('login.hidePassword') : t('login.showPassword')"
            :aria-pressed="shown"
            @click="shown = !shown"
          >
            <EyeOff v-if="shown" class="size-[18px]" aria-hidden="true" />
            <Eye v-else class="size-[18px]" aria-hidden="true" />
          </button>
        </div>
        <!-- Always in the page, so that screen readers announce the error the moment it is written; without
             one it takes no room, and the button sits right under the field. -->
        <p id="login-error" role="alert" class="text-[13px] text-bad" :class="error ? '' : '-mt-3.5'">{{ error }}</p>
        <button
          type="submit"
          class="login-go flex h-[54px] items-center justify-center gap-2.5 rounded-[14px] bg-strong font-display text-base font-semibold text-on-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-highlight disabled:cursor-default disabled:opacity-45"
          :disabled="pending || warping || password.length === 0"
        >
          <LoaderCircle v-if="pending" class="size-4 animate-spin" aria-hidden="true" />
          {{ pending ? t("login.signingIn") : t("login.signIn") }}
          <ArrowRight v-if="!pending" class="size-4" aria-hidden="true" />
        </button>
      </form>
    </div>

    <footer
      class="absolute inset-x-4 bottom-5 z-[2] flex flex-wrap justify-center gap-4 sm:inset-x-6 sm:bottom-7 sm:justify-between"
    >
      <span class="eq-label inline-flex items-center gap-2">
        <span class="size-[7px] bg-ok" aria-hidden="true" />
        {{ t("login.private") }}
      </span>
      <span class="eq-label hidden sm:inline">{{ t("login.singleOwner") }}</span>
    </footer>
  </main>
</template>

<style scoped>
/*
 * The sky and the glass of the mockup: a radial night (or a pale dawn in the light theme) under the
 * clouds, a card and a field of frosted glass. The text keeps the tokens of the theme.
 */
.login {
  --login-sky: radial-gradient(120% 90% at 50% 40%, #ffffff 0%, #f1eefb 50%, #e4dff6 100%);
  --login-glass: rgb(255 255 255 / 0.62);
  --login-field: rgb(255 255 255 / 0.85);
  --login-halo: #5246c4;
  background: var(--login-sky);
}
.dark .login {
  --login-sky: radial-gradient(120% 90% at 50% 40%, #1b1650 0%, #0e0c22 55%, #07061a 100%);
  --login-glass: rgb(22 19 56 / 0.55);
  --login-field: rgb(255 255 255 / 0.06);
  --login-halo: #a99bf5;
}
.login-center {
  min-height: calc(100dvh - 72px);
  transition:
    opacity 0.5s,
    transform 0.7s cubic-bezier(0.55, 0, 0.9, 0.35);
}
/* When the dome opens, the card and the mark step back into the stars. */
.warp .login-center {
  opacity: 0;
  transform: scale(0.9);
}
.login-halo {
  background: radial-gradient(closest-side, var(--login-halo), transparent);
  filter: blur(22px);
  opacity: 0.55;
}
.login-card {
  background: var(--login-glass);
  box-shadow:
    inset 0 0 0 1px var(--line),
    0 30px 80px -30px rgb(10 8 40 / 0.6);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
}
.login-card.shake {
  animation: shake 0.45s ease-in-out;
}
@keyframes shake {
  20% {
    transform: translateX(-10px) rotate(-2deg);
  }
  40% {
    transform: translateX(9px) rotate(2deg);
  }
  60% {
    transform: translateX(-6px);
  }
  80% {
    transform: translateX(4px);
  }
}
.login-field {
  background: var(--login-field);
  box-shadow: inset 0 0 0 1px var(--line);
  transition: box-shadow 0.2s;
}
/*
 * A password manager fills the field: the browser paints it yellow (or blue), over the glass. Its own
 * background is kept to the letters, invisible, and the text keeps the colour of the theme.
 */
.login-field input:-webkit-autofill,
.login-field input:-webkit-autofill:hover,
.login-field input:-webkit-autofill:focus {
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: var(--ink);
  caret-color: var(--ink);
  transition: background-color 600000s 0s;
}
.login-field:focus-within {
  box-shadow:
    inset 0 0 0 2px var(--highlight),
    0 0 0 6px var(--highlight-soft);
}
.login-go {
  transition:
    transform 0.15s,
    opacity 0.2s;
}
.login-go:hover:not(:disabled) {
  transform: translateY(-1px);
}
/* The language and theme menus as the mockup's outlined chips, 44 px high to be tapped on a phone. */
.login-chips :deep(button) {
  height: 2.75rem;
  min-width: 2.75rem;
  border-radius: 12px;
  padding-inline: 12px;
  color: var(--mute);
  box-shadow: inset 0 0 0 1px var(--line);
}
.login-chips :deep(button:hover) {
  color: var(--ink);
}
@media (min-width: 640px) {
  .login-chips :deep(button) {
    height: 2.5rem;
    min-width: 2.5rem;
  }
}
@media (prefers-reduced-motion: reduce) {
  .login *,
  .login {
    animation: none !important;
    transition: none !important;
  }
}
</style>
