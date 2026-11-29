<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { toast } from "vue-sonner";
import { LogOut, MonitorSmartphone } from "@lucide/vue";
import { MonoLabel, SectionHeader } from "@/components/equinox";
import ConnectionsSection from "@/components/github/ConnectionsSection.vue";
import ThemeSegments from "@/components/shell/ThemeSegments.vue";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { LOCALE_NAMES, LOCALES, type Locale, setLocale } from "@/i18n";
import { ApiError, errorMessage } from "@/lib/api";
import { useAccountStore } from "@/stores/account";
import { useSessionStore } from "@/stores/session";

// The page Account (spec #195): the email of the owner, the only data of an account; the language and the
// theme of this Device, kept on it; the GitHub connections (ADR 0035); and signing out this Device, or
// every Device after a confirmation, a lost phone being signed out. The password of the Observatory is
// changed by sudo nebula configure password observatory, never here (ADR 0017).
const { t, locale } = useI18n();
const account = useAccountStore();
const session = useSessionStore();
const router = useRouter();
const confirming = ref(false);
const pending = ref(false);

function chooseLanguage(value: unknown) {
  // A segment pressed again stays on: a language is always chosen.
  if (typeof value === "string" && (LOCALES as readonly string[]).includes(value)) setLocale(value as Locale);
}

async function logout(everywhere: boolean) {
  pending.value = true;
  try {
    await session.logout(everywhere);
  } catch (caught) {
    // Already signed out, from another Device for instance: nothing more to do.
    if (!(caught instanceof ApiError && caught.status === 401)) {
      toast.error(errorMessage(caught));
      pending.value = false;
      return;
    }
    session.closed();
  }
  pending.value = false;
  confirming.value = false;
  await router.replace({ name: "login" });
}
</script>

<template>
  <div class="flex w-full flex-col gap-12">
    <section class="flex flex-col gap-4" :aria-label="t('accountPage.owner')">
      <h1 class="font-display text-4xl leading-none font-semibold tracking-[-0.03em] md:text-5xl">{{ t("account.label") }}</h1>
      <dl class="flex flex-col">
        <div class="flex flex-wrap items-baseline gap-3 border-y border-line py-3">
          <MonoLabel as="dt">{{ t("accountPage.owner") }}</MonoLabel>
          <dd class="ml-auto min-w-0 font-display text-lg font-semibold break-all md:text-[22px]">{{ account.email ?? t("accountPage.noEmail") }}</dd>
        </div>
        <div class="flex flex-wrap items-baseline gap-3 border-b border-line py-3">
          <MonoLabel as="dt">{{ t("accountPage.version") }}</MonoLabel>
          <dd class="ml-auto min-w-0 font-mono text-sm break-all">{{ account.version ?? t("accountPage.noVersion") }}</dd>
        </div>
        <div v-if="account.available" class="flex flex-wrap items-baseline gap-3 border-b border-line py-3">
          <MonoLabel as="dt">{{ t("accountPage.available") }}</MonoLabel>
          <dd class="ml-auto flex min-w-0 flex-col items-end gap-1 text-right">
            <span class="font-mono text-sm break-all">{{ account.available.version }}</span>
            <span class="text-sm text-mute">
              {{ account.available.major ? t("inbox.versionAvailable.descriptionMajor") : t("inbox.versionAvailable.description") }}
              <code class="font-mono">sudo nebula update</code>
            </span>
            <a :href="account.available.url" class="text-sm underline underline-offset-2">{{ t("inbox.versionAvailable.notes") }}</a>
          </dd>
        </div>
      </dl>
      <p class="text-[15px] leading-relaxed text-mute">{{ t("accountPage.ownerHint") }}</p>
    </section>

    <section class="flex flex-col gap-5" aria-labelledby="account-device">
      <SectionHeader id="account-device" :index="1" :title="t('accountPage.device')" />
      <p class="-mt-2 text-sm text-mute">{{ t("accountPage.deviceHint") }}</p>
      <div class="flex flex-col gap-2.5 border-t border-line pt-4">
        <MonoLabel id="account-language">{{ t("language.label") }}</MonoLabel>
        <ToggleGroup
          type="single"
          size="lg"
          class="flex-wrap justify-start"
          :model-value="locale"
          aria-labelledby="account-language"
          @update:model-value="chooseLanguage"
        >
          <ToggleGroupItem v-for="code in LOCALES" :key="code" :value="code" :lang="code" :aria-label="LOCALE_NAMES[code]" class="h-11 min-w-11 uppercase">
            {{ code }}
          </ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div class="flex flex-col gap-2.5 border-t border-line pt-4">
        <MonoLabel>{{ t("theme.label") }}</MonoLabel>
        <ThemeSegments class="flex-wrap justify-start" />
      </div>
    </section>

    <ConnectionsSection :index="2" />

    <section class="flex flex-col gap-5" aria-labelledby="account-sign-out">
      <SectionHeader id="account-sign-out" :index="3" :title="t('account.signOut')" />
      <p class="-mt-2 text-sm text-mute">{{ t("accountPage.signOutHint") }}</p>
      <div class="flex flex-col gap-2.5 sm:flex-row">
        <Button variant="outline" size="lg" :disabled="pending" @click="logout(false)">
          <LogOut aria-hidden="true" />
          {{ t("account.signOut") }}
        </Button>
        <Button variant="destructive" size="lg" :disabled="pending" @click="confirming = true">
          <MonitorSmartphone aria-hidden="true" />
          {{ t("account.signOutEverywhere") }}
        </Button>
      </div>
    </section>

    <AlertDialog v-model:open="confirming">
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{{ t("account.everywhereTitle") }}</AlertDialogTitle>
          <AlertDialogDescription>{{ t("account.everywhereDescription") }}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel :disabled="pending">{{ t("account.cancel") }}</AlertDialogCancel>
          <AlertDialogAction class="bg-bad text-on-bad hover:bg-bad/90" :disabled="pending" @click.prevent="logout(true)">
            <MonitorSmartphone aria-hidden="true" />
            {{ t("account.signOutEverywhere") }}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </div>
</template>
