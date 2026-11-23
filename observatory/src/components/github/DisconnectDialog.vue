<script setup lang="ts">
import { computed, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ExternalLink, LoaderCircle, TriangleAlert, Unplug } from "@lucide/vue";
import type { Disconnection, GithubConnection } from "../../../shared/github";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, errorMessage } from "@/lib/api";
import { useGithubStore } from "@/stores/github";

// Disconnects an account of GitHub (ADR 0035): the Protos it touches, then the password typed again. When GitHub cannot
// uninstall its App, nothing is erased and "Forget anyway" is offered, which leaves the App installed there. Once done, it
// leads to the deletion of the App, which its owner alone can do.
const connection = defineModel<GithubConnection | null>("connection", { required: true });
const { t } = useI18n();
const github = useGithubStore();
const id = useId();

/** Kept while the dialog closes. */
const shown = ref<GithubConnection | null>(null);
const password = ref("");
const error = ref("");
const busy = ref(false);
/** Whether GitHub could not uninstall its App: what is asked next is to forget it. */
const notUninstalled = ref(false);
const done = ref<Disconnection | null>(null);
const noKey = computed(() => shown.value?.state === "needs-key");
const forgets = computed(() => notUninstalled.value || noKey.value);

watch(connection, (now) => {
  if (!now) return;
  shown.value = now;
  password.value = "";
  error.value = "";
  notUninstalled.value = false;
  done.value = null;
});

async function disconnect() {
  if (busy.value || !shown.value) return;
  busy.value = true;
  error.value = "";
  try {
    done.value = await github.disconnect(shown.value.id, { password: password.value, forget: forgets.value });
  } catch (caught) {
    error.value = errorMessage(caught);
    if (caught instanceof ApiError && caught.notUninstalled) notUninstalled.value = true;
  } finally {
    password.value = "";
    busy.value = false;
  }
}
</script>

<template>
  <Dialog :open="connection !== null" @update:open="(open) => { if (!open && !busy) connection = null; }">
    <DialogContent v-if="shown" class="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg">
      <div v-if="done" class="grid min-w-0 gap-5">
        <DialogHeader>
          <DialogTitle class="break-words">{{ t("github.disconnect.done", { account: done.account }) }}</DialogTitle>
          <DialogDescription>{{ t(done.uninstalled ? "github.disconnect.uninstalled" : "github.disconnect.forgotten") }}</DialogDescription>
        </DialogHeader>
        <p v-if="done.error" class="m-0 text-[13px] break-words text-warn">{{ done.error }}</p>
        <p class="m-0 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute">
          {{ t("github.disconnect.deleteHint") }}
          <template v-if="done.protos.length">{{ t("github.disconnect.keepHint") }}</template>
        </p>
        <DialogFooter>
          <Button type="button" variant="ghost" @click="connection = null">{{ t("github.disconnect.close") }}</Button>
          <Button as="a" :href="done.delete_url" variant="destructive">
            <ExternalLink aria-hidden="true" />
            {{ t("github.disconnect.delete") }}
          </Button>
        </DialogFooter>
      </div>
      <form v-else class="grid min-w-0 gap-5" @submit.prevent="disconnect">
        <DialogHeader>
          <DialogTitle class="break-words">{{ t("github.disconnect.title", { account: shown.account }) }}</DialogTitle>
          <DialogDescription>{{ t("github.disconnect.description") }}</DialogDescription>
        </DialogHeader>
        <div class="grid gap-2 text-sm">
          <template v-if="shown.protos.length">
            <p class="m-0">{{ t("github.disconnect.protos") }}</p>
            <span class="flex flex-wrap gap-1.5">
              <Badge v-for="proto in shown.protos" :key="proto" variant="outline" class="font-normal break-all">{{ proto }}</Badge>
            </span>
          </template>
          <p v-else class="m-0 text-mute">{{ t("github.disconnect.noProto") }}</p>
        </div>
        <p role="alert" class="m-0 text-[13px] break-words text-bad" :class="{ hidden: !error }">
          <b v-if="notUninstalled" class="block">{{ t("github.disconnect.nothingErased") }}</b>
          {{ error }}
        </p>
        <p v-if="forgets" class="m-0 flex items-start gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="status">
          <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warn" aria-hidden="true" />
          {{ t(noKey ? "github.disconnect.noKeyWarning" : "github.disconnect.forgetWarning") }}
        </p>
        <div class="grid gap-2">
          <Label :for="`${id}-password`">{{ t("github.disconnect.password") }}</Label>
          <Input :id="`${id}-password`" v-model="password" type="password" autocomplete="current-password" required />
        </div>
        <DialogFooter>
          <Button type="button" variant="ghost" :disabled="busy" @click="connection = null">{{ t("common.cancel") }}</Button>
          <Button type="submit" variant="destructive" :disabled="busy || password === ''">
            <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
            <Unplug v-else aria-hidden="true" />
            {{ t(forgets ? "github.disconnect.forget" : "github.disconnect.open") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
