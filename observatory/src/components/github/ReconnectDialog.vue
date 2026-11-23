<script setup lang="ts">
import { ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ArrowRight, ExternalLink, LoaderCircle, TriangleAlert } from "@lucide/vue";
import { CONNECTION_LEVELS, type ConnectionLevel, DEFAULT_CONNECTION_LEVEL, type GithubConnection, type LostAccount } from "../../../shared/github";
import { MonoLabel } from "@/components/equinox";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { errorMessage } from "@/lib/api";
import { useTheme } from "@/lib/theme";
import { useGithubStore } from "@/stores/github";

// Connects an account of GitHub again (ADR 0035), disconnected or without a key GitHub accepts: by a new private key of its
// App, given once and kept by the server alone, or by a new App, from the page that asks GitHub for it.
const account = defineModel<LostAccount | null>("account", { required: true });
const { t, locale } = useI18n();
const github = useGithubStore();
const theme = useTheme();
const id = useId();

/** Kept while the dialog closes. */
const shown = ref<LostAccount | null>(null);
const how = ref<"same" | "new">("same");
const key = ref("");
const level = ref<ConnectionLevel>(DEFAULT_CONNECTION_LEVEL);
const createRepositories = ref(false);
const password = ref("");
const error = ref("");
const busy = ref(false);
const done = ref<GithubConnection | null>(null);

watch(account, (now) => {
  key.value = "";
  password.value = "";
  error.value = "";
  done.value = null;
  if (!now) return;
  shown.value = now;
  how.value = "same";
  level.value = now.level ?? DEFAULT_CONNECTION_LEVEL;
  createRepositories.value = now.create_repositories;
});

async function readFile(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0];
  // The server refuses what is no key: nothing of a large file is read.
  if (file && file.size <= 10_000) key.value = await file.text();
}

async function reconnect() {
  if (busy.value || !shown.value) return;
  busy.value = true;
  error.value = "";
  try {
    const what = how.value === "same" ? { key: key.value } : { level: level.value, createRepositories: createRepositories.value };
    const answer = await github.reconnect(shown.value.id, { password: password.value, ...what });
    if (answer.page) {
      window.location.assign(`${answer.page}?lang=${locale.value}&theme=${theme.store.value}`);
      return;
    }
    key.value = "";
    done.value = answer.connection ?? null;
  } catch (caught) {
    error.value = errorMessage(caught);
  } finally {
    password.value = "";
    busy.value = false;
  }
}
</script>

<template>
  <Dialog :open="account !== null" @update:open="(open) => { if (!open && !busy) account = null; }">
    <DialogContent v-if="shown" class="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg">
      <div v-if="done" class="grid min-w-0 gap-5">
        <DialogHeader>
          <DialogTitle class="break-words">{{ t("github.reconnect.done", { account: done.account }) }}</DialogTitle>
          <DialogDescription>{{ t(done.state === "active" ? "github.reconnect.active" : done.state === "suspended" ? "github.hints.suspended" : "github.reconnect.install") }}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button type="button" variant="ghost" @click="account = null">{{ t("github.disconnect.close") }}</Button>
          <Button v-if="(done.state === 'pending-install' || done.state === 'missing') && done.install_url" as="a" :href="done.install_url">
            <ExternalLink aria-hidden="true" />
            {{ t("github.resume") }}
          </Button>
        </DialogFooter>
      </div>
      <form v-else class="grid min-w-0 gap-5" @submit.prevent="reconnect">
        <DialogHeader>
          <DialogTitle class="break-words">{{ t("github.reconnect.title", { account: shown.account }) }}</DialogTitle>
          <DialogDescription>{{ t("github.reconnect.description") }}</DialogDescription>
        </DialogHeader>

        <fieldset class="m-0 grid min-w-0 gap-1 border-0 p-0">
          <legend class="mb-1 p-0"><MonoLabel>{{ t("github.reconnect.how") }}</MonoLabel></legend>
          <label v-for="value in (['same', 'new'] as const)" :key="value" :for="`${id}-${value}`" class="flex min-h-11 cursor-pointer items-start gap-3 rounded-lg px-1 py-2 hover:bg-raise-2">
            <input :id="`${id}-${value}`" v-model="how" type="radio" :name="`${id}-how`" :value="value" class="mt-1 size-4 shrink-0 accent-highlight" />
            <span class="flex min-w-0 flex-col">
              <span class="text-sm font-medium">{{ t(`github.reconnect.${value}`) }}</span>
              <span class="text-[13px] leading-snug text-mute">{{ t(`github.reconnect.${value}Hint`) }}</span>
            </span>
          </label>
        </fieldset>

        <div v-if="how === 'same'" class="grid min-w-0 gap-3">
          <a v-if="shown.settings_url" :href="shown.settings_url" target="_blank" rel="noopener noreferrer" class="inline-flex min-h-11 items-center gap-1.5 text-sm md:min-h-0">
            {{ t("github.reconnect.settings") }}
            <ExternalLink class="size-3.5 shrink-0" aria-hidden="true" />
          </a>
          <div class="grid gap-2">
            <Label :for="`${id}-file`">{{ t("github.reconnect.file") }}</Label>
            <Input :id="`${id}-file`" type="file" accept=".pem" class="h-11" @change="readFile" />
          </div>
          <div class="grid min-w-0 gap-2">
            <Label :for="`${id}-key`">{{ t("github.reconnect.paste") }}</Label>
            <Textarea :id="`${id}-key`" v-model="key" class="max-h-40 font-mono text-xs [-webkit-text-security:disc]" autocapitalize="none" autocomplete="off" spellcheck="false" maxlength="10000" />
          </div>
          <p class="m-0 text-[13px] leading-snug text-mute">{{ t("github.reconnect.keep") }}</p>
        </div>

        <template v-else>
          <fieldset class="m-0 grid min-w-0 gap-1 border-0 p-0">
            <legend class="mb-1 p-0"><MonoLabel>{{ t("github.connect.level") }}</MonoLabel></legend>
            <label v-for="value in CONNECTION_LEVELS" :key="value" :for="`${id}-${value}`" class="flex min-h-11 cursor-pointer items-start gap-3 rounded-lg px-1 py-2 hover:bg-raise-2">
              <input :id="`${id}-${value}`" v-model="level" type="radio" :name="`${id}-level`" :value="value" class="mt-1 size-4 shrink-0 accent-highlight" />
              <span class="flex min-w-0 flex-col">
                <span class="text-sm font-medium">{{ t(`github.levels.${value}`) }}</span>
                <span class="text-[13px] leading-snug text-mute">{{ t(`github.levelHints.${value}`) }}</span>
              </span>
            </label>
            <p v-if="level === 'full'" class="m-0 flex items-start gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="status">
              <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warn" aria-hidden="true" />
              {{ t("github.connect.fullWarning") }}
            </p>
          </fieldset>
          <div v-if="shown.kind === 'organization'" class="grid gap-2">
            <div class="flex items-start gap-3 px-1">
              <Checkbox :id="`${id}-create`" class="mt-0.5" :model-value="createRepositories" :aria-describedby="`${id}-create-hint`" @update:model-value="(on) => (createRepositories = on === true)" />
              <div class="flex min-w-0 flex-col gap-1">
                <Label :for="`${id}-create`">{{ t("github.connect.create") }}</Label>
                <p :id="`${id}-create-hint`" class="m-0 text-[13px] leading-snug text-mute">{{ t("github.connect.createHint") }}</p>
              </div>
            </div>
            <p v-if="createRepositories" class="m-0 flex items-start gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="status">
              <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warn" aria-hidden="true" />
              {{ t("github.connect.createWarning") }}
            </p>
          </div>
          <a v-if="shown.delete_url" :href="shown.delete_url" target="_blank" rel="noopener noreferrer" class="inline-flex min-h-11 items-center gap-1.5 text-sm md:min-h-0">
            {{ t("github.reconnect.deleteFormer") }}
            <ExternalLink class="size-3.5 shrink-0" aria-hidden="true" />
          </a>
        </template>

        <div class="grid gap-2">
          <Label :for="`${id}-password`">{{ t("github.connect.password") }}</Label>
          <Input :id="`${id}-password`" v-model="password" type="password" autocomplete="current-password" required />
        </div>
        <p role="alert" class="m-0 text-[13px] break-words text-bad" :class="{ hidden: !error }">{{ error }}</p>
        <DialogFooter>
          <Button type="button" variant="ghost" :disabled="busy" @click="account = null">{{ t("common.cancel") }}</Button>
          <Button type="submit" :disabled="busy || password === '' || (how === 'same' && key.trim() === '')">
            <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
            <ArrowRight v-else aria-hidden="true" />
            {{ t("github.reconnect.open") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
