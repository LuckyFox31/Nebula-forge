<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRouter } from "vue-router";
import { ExternalLink, LoaderCircle } from "@lucide/vue";
import type { GithubConnection } from "../../shared/github";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { takeReturn } from "@/lib/github-return";
import { useGithubStore } from "@/stores/github";

// Where GitHub comes back to (ADR 0035), its code and its state already out of the address (lib/github-return.ts): the
// page sends them to the API itself, in the body of a request of its own, then leads to the installation of the App. A
// return after an installation or a change only reads the connections again.
const { t } = useI18n();
const router = useRouter();
const github = useGithubStore();
const connected = ref<GithubConnection | null>(null);
const error = ref("");

onMounted(async () => {
  const back = takeReturn();
  if (back?.kind === "created") {
    try {
      connected.value = await github.complete({ code: back.code, state: back.state });
    } catch (caught) {
      error.value = errorMessage(caught);
    }
    return;
  }
  // Nothing held: the page was reloaded.
  if (back) await github.refresh();
  await router.replace({ name: "account" });
});
</script>

<template>
  <div class="flex w-full max-w-2xl flex-col gap-5">
    <template v-if="connected">
      <h1 class="font-display text-3xl leading-tight font-semibold tracking-[-0.03em] break-words md:text-4xl">{{ t("github.back.created", { account: connected.account }) }}</h1>
      <p class="text-[15px] leading-relaxed text-mute">{{ t("github.back.install") }}</p>
      <p class="rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute">{{ t("github.connect.protect") }}</p>
      <div class="flex flex-col gap-2.5 sm:flex-row">
        <Button v-if="connected.install_url" as="a" :href="connected.install_url" size="lg">
          <ExternalLink aria-hidden="true" />
          {{ t("github.resume") }}
        </Button>
        <Button :as="RouterLink" :to="{ name: 'account' }" variant="outline" size="lg">{{ t("github.back.later") }}</Button>
      </div>
    </template>
    <template v-else-if="error">
      <h1 class="font-display text-3xl leading-tight font-semibold tracking-[-0.03em] md:text-4xl">{{ t("github.back.failed") }}</h1>
      <p role="alert" class="rounded-xl bg-warn-soft px-3.5 py-3 text-sm leading-normal break-words">{{ error }}</p>
      <p class="text-[15px] leading-relaxed text-mute">{{ t("github.back.failedHint") }}</p>
      <div class="flex flex-col gap-2.5 sm:flex-row">
        <Button :as="RouterLink" :to="{ name: 'account' }" size="lg">{{ t("github.back.account") }}</Button>
        <Button as="a" href="https://github.com/settings/apps" variant="outline" size="lg">
          <ExternalLink aria-hidden="true" />
          {{ t("github.back.apps") }}
        </Button>
      </div>
    </template>
    <p v-else class="flex items-center gap-2.5 text-[15px] text-mute" role="status">
      <LoaderCircle class="size-4 animate-spin" aria-hidden="true" />
      {{ t("github.back.working") }}
    </p>
  </div>
</template>
