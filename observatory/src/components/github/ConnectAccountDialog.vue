<script setup lang="ts">
import { computed, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ArrowRight, LoaderCircle, TriangleAlert } from "@lucide/vue";
import { CONNECTION_KINDS, type ConnectionKind, type ConnectionLevel, DEFAULT_CONNECTION_LEVEL } from "../../../shared/github";
import { MonoLabel } from "@/components/equinox";
import LevelFieldset from "./LevelFieldset.vue";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { errorMessage } from "@/lib/api";
import { useTheme } from "@/lib/theme";
import { useGithubStore } from "@/stores/github";

// Connects an account of GitHub (ADR 0035): an organization or the personal account, what its App may do, and the
// password typed again. Then the page whose form asks GitHub for the App opens, out of the interface: a full load, since
// it is the only document that may post to GitHub. With organization, it connects the organization of the Protos
// (ADR 0038), by the same path: an organization whose App has what the Protos need, the creation of repositories
// included, which the CLI gives it whatever is asked.
const props = withDefaults(defineProps<{ organization?: boolean }>(), { organization: false });
const open = defineModel<boolean>("open", { required: true });
const { t, locale } = useI18n();
const github = useGithubStore();
const theme = useTheme();
const id = useId();

const kind = ref<ConnectionKind>("organization");
const account = ref("");
const level = ref<ConnectionLevel>(DEFAULT_CONNECTION_LEVEL);
const createRepositories = ref(false);
const password = ref("");
const error = ref("");
const busy = ref(false);
/** GitHub lets no App create a repository on a personal account. */
const creates = computed(() => props.organization || (kind.value === "organization" && createRepositories.value));

watch(open, (now) => {
  if (now) return;
  kind.value = "organization";
  account.value = "";
  level.value = DEFAULT_CONNECTION_LEVEL;
  createRepositories.value = false;
  password.value = "";
  error.value = "";
});

function chooseKind(value: unknown) {
  // A segment pressed again stays on.
  if (!(CONNECTION_KINDS as readonly unknown[]).includes(value)) return;
  kind.value = value as ConnectionKind;
  if (kind.value === "user") createRepositories.value = false;
}

async function connect() {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const page = await github.start(
      props.organization
        ? { account: account.value.trim(), kind: "organization", level: "full", createRepositories: true, organization: true, password: password.value }
        : { account: account.value.trim(), kind: kind.value, level: level.value, createRepositories: creates.value, password: password.value },
    );
    window.location.assign(`${page}?lang=${locale.value}&theme=${theme.store.value}`);
  } catch (caught) {
    error.value = errorMessage(caught);
    busy.value = false;
  } finally {
    password.value = "";
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg">
      <form class="grid min-w-0 gap-5" @submit.prevent="connect">
        <DialogHeader v-if="organization">
          <DialogTitle>{{ t("github.organization.title") }}</DialogTitle>
          <DialogDescription>{{ t("github.organization.description") }}</DialogDescription>
        </DialogHeader>
        <DialogHeader v-else>
          <DialogTitle>{{ t("github.connect.title") }}</DialogTitle>
          <DialogDescription>{{ t("github.connect.description") }}</DialogDescription>
        </DialogHeader>

        <div v-if="!organization" class="grid gap-2">
          <MonoLabel :id="`${id}-kind`">{{ t("github.connect.kind") }}</MonoLabel>
          <ToggleGroup type="single" size="lg" class="flex-wrap justify-start" :model-value="kind" :aria-labelledby="`${id}-kind`" @update:model-value="chooseKind">
            <ToggleGroupItem v-for="value in CONNECTION_KINDS" :key="value" :value="value" class="h-11">{{ t(`github.kinds.${value}`) }}</ToggleGroupItem>
          </ToggleGroup>
        </div>

        <div class="grid gap-2">
          <Label :for="`${id}-account`">{{ t(`github.connect.account.${kind}`) }}</Label>
          <Input :id="`${id}-account`" v-model="account" autocapitalize="none" autocomplete="off" spellcheck="false" maxlength="100" required />
        </div>

        <template v-if="organization">
          <p class="m-0 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute">{{ t("github.organization.what") }}</p>
          <p class="m-0 flex items-start gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="status">
            <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warn" aria-hidden="true" />
            {{ t("github.connect.createWarning") }}
          </p>
        </template>

        <LevelFieldset v-if="!organization" v-model="level" />

        <div v-if="!organization" class="grid gap-2">
          <div class="flex items-start gap-3 px-1">
            <Checkbox
              :id="`${id}-create`"
              class="mt-0.5"
              :model-value="creates"
              :disabled="kind === 'user'"
              :aria-describedby="`${id}-create-hint`"
              @update:model-value="(on) => (createRepositories = on === true)"
            />
            <div class="flex min-w-0 flex-col gap-1">
              <Label :for="`${id}-create`" :class="{ 'text-faint': kind === 'user' }">{{ t("github.connect.create") }}</Label>
              <p :id="`${id}-create-hint`" class="m-0 text-[13px] leading-snug text-mute">{{ t(kind === "user" ? "github.connect.createPersonal" : "github.connect.createHint") }}</p>
            </div>
          </div>
          <p v-if="creates" class="m-0 flex items-start gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="status">
            <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warn" aria-hidden="true" />
            {{ t("github.connect.createWarning") }}
          </p>
        </div>

        <p v-if="!organization" class="m-0 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute">{{ t("github.connect.protect") }}</p>

        <div class="grid gap-2">
          <Label :for="`${id}-password`">{{ t("github.connect.password") }}</Label>
          <Input :id="`${id}-password`" v-model="password" type="password" autocomplete="current-password" required />
        </div>
        <p role="alert" class="m-0 text-[13px] break-words text-bad" :class="{ hidden: !error }">{{ error }}</p>
        <DialogFooter>
          <Button type="button" variant="ghost" :disabled="busy" @click="open = false">{{ t("common.cancel") }}</Button>
          <Button type="submit" :disabled="busy || account.trim() === '' || password === ''">
            <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
            <ArrowRight v-else aria-hidden="true" />
            {{ t("github.connect.submit") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
