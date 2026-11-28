<script setup lang="ts">
import { computed, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ArrowRight, ExternalLink, LoaderCircle, Plus, TriangleAlert } from "@lucide/vue";
import { MonoLabel } from "@/components/equinox";
import ActionStatus from "@/components/ActionStatus.vue";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActionsStore } from "@/stores/actions";
import { useGithubStore } from "@/stores/github";

// Creates a Proto as nebula proto create does: its repository, its folder and its Claude session. The
// CLI alone judges the name: its refusal (invalid, reserved or taken) shows as is, in the dialog.
// With other accounts connected (ADR 0035), the organization of its repository is chosen, that of the Protos by default;
// an account where none can be created says why. When the access to the new repository is missing, the dialog says where
// to grant it. A local Proto, a git repository without GitHub, is always one of the choices; while the organization of
// the Protos is not connected (ADR 0038), it is the default one, and the dialog says why, and where to connect it.
// compactOnPhone: on a phone, the trigger is a filled icon button of 44 px, at the head of every page.
withDefaults(defineProps<{ variant?: "default" | "outline"; size?: "default" | "sm"; compactOnPhone?: boolean }>(), {
  variant: "default",
  size: "sm",
  compactOnPhone: false,
});
const { t } = useI18n();
const actions = useActionsStore();
const github = useGithubStore();
const id = useId();
const open = ref(false);
const name = ref("");
const created = ref<string | null>(null);
const state = computed(() => {
  const last = created.value === null ? undefined : actions.states[created.value];
  return last?.target.action === "create" ? last : undefined;
});
/** The accounts to choose from, the organization of the Protos first; none while they are not known. */
const accounts = computed(() => github.connections ?? []);
/** Whether the connections are read and the organization of the Protos is not among them: no Proto has a repository yet. */
const noOrganization = computed(() => github.connections !== null && !github.connections.some((each) => each.managed));
/** The choice of a local Proto, among the ids of the connections. */
const LOCAL = "local";
/** The id of the connection chosen, or LOCAL; null for the default: the organization of the Protos, else a local Proto. */
const chosen = ref<string | null>(null);
const local = computed(() => chosen.value === LOCAL || (chosen.value === null && noOrganization.value));
const account = computed(() => accounts.value.find((each) => !each.managed && each.id === chosen.value && each.creation_refusal === null) ?? null);
/** The Proto just created without its access to its repository, and where to grant it. */
const outOfReach = ref<{ proto: string; warning: string; url: string | null } | null>(null);

watch(open, (now) => {
  if (now) {
    chosen.value = null;
    outOfReach.value = null;
    github.load();
  }
});

const busy = computed(() => state.value?.status === "running");

async function create() {
  const proto = name.value.trim();
  if (!proto || busy.value) return;
  created.value = proto;
  const into = local.value ? null : account.value;
  const body = { name: proto, ...(local.value ? { local: true } : into ? { account: into.account } : {}) };
  if (await actions.run(proto, "create", null, body)) {
    const warning = actions.states[proto]?.warning ?? null;
    name.value = "";
    created.value = null;
    if (warning && open.value) outOfReach.value = { proto, warning, url: into?.manage_url ?? into?.install_url ?? null };
    else open.value = false;
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogTrigger as-child>
      <Button :variant="variant" :size="size" :class="{ 'max-md:size-11 max-md:px-0 max-md:has-[>svg]:px-0': compactOnPhone }">
        <Plus :class="{ 'max-md:size-5': compactOnPhone }" aria-hidden="true" />
        <span :class="{ 'max-md:sr-only': compactOnPhone }">{{ t("newProto.open") }}</span>
      </Button>
    </DialogTrigger>
    <DialogContent class="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-md">
      <div v-if="outOfReach" class="grid min-w-0 gap-4">
        <DialogHeader>
          <DialogTitle class="px-6 wrap-anywhere sm:pl-0">{{ t("newProto.outOfReach", { proto: outOfReach.proto }) }}</DialogTitle>
          <DialogDescription>{{ t("newProto.outOfReachHint") }}</DialogDescription>
        </DialogHeader>
        <p class="m-0 flex items-start gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="status">
          <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warn" aria-hidden="true" />
          <span class="min-w-0 break-words">{{ outOfReach.warning }}</span>
        </p>
        <DialogFooter>
          <Button type="button" variant="ghost" @click="open = false">{{ t("newProto.close") }}</Button>
          <Button v-if="outOfReach.url" as-child>
            <a :href="outOfReach.url" target="_blank" rel="noopener noreferrer">
              {{ t("newProto.grant") }}
              <ExternalLink aria-hidden="true" />
            </a>
          </Button>
        </DialogFooter>
      </div>
      <form v-else class="grid min-w-0 gap-4" @submit.prevent="create">
        <DialogHeader>
          <DialogTitle>{{ t("newProto.title") }}</DialogTitle>
          <DialogDescription>{{ t("newProto.description") }}</DialogDescription>
        </DialogHeader>
        <div class="grid gap-2">
          <Label for="new-proto-name">{{ t("newProto.name") }}</Label>
          <Input id="new-proto-name" v-model="name" autocapitalize="none" autocomplete="off" spellcheck="false" required />
          <p class="text-sm text-muted-foreground">{{ t("newProto.hint") }}</p>
        </div>
        <div v-if="noOrganization" class="grid gap-2 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute" role="status">
          <p class="m-0">{{ t("newProto.noOrganization") }}</p>
          <RouterLink :to="{ name: 'account', hash: '#github-organization' }" class="inline-flex min-h-11 items-center gap-1.5 font-medium md:min-h-0" @click="open = false">
            {{ t("newProto.connectOrganization") }}
            <ArrowRight class="size-3.5 shrink-0" aria-hidden="true" />
          </RouterLink>
        </div>
        <fieldset v-if="github.connections !== null" class="m-0 grid min-w-0 gap-1 border-0 p-0">
          <legend class="mb-1 p-0"><MonoLabel>{{ t("newProto.account") }}</MonoLabel></legend>
          <label
            v-for="each in accounts"
            :key="each.id"
            :for="`${id}-${each.id}`"
            class="flex min-h-11 items-start gap-3 rounded-lg px-1 py-2"
            :class="each.creation_refusal ? 'cursor-not-allowed' : 'cursor-pointer hover:bg-raise-2'"
          >
            <input
              :id="`${id}-${each.id}`"
              type="radio"
              :name="`${id}-account`"
              :value="each.id"
              :checked="each.managed ? !local && account === null : !local && account?.id === each.id"
              :disabled="busy || each.creation_refusal !== null"
              class="mt-1 size-4 shrink-0 accent-highlight"
              @change="chosen = each.managed ? null : each.id"
            />
            <span class="flex min-w-0 flex-col">
              <span class="text-sm font-medium break-all" :class="{ 'text-faint': each.creation_refusal }">{{ each.account }}</span>
              <span v-if="each.managed" class="text-[13px] leading-snug text-mute">{{ t("newProto.defaultAccount") }}</span>
              <span v-else-if="each.creation_refusal" class="text-[13px] leading-snug text-mute">{{ t(`newProto.refusals.${each.creation_refusal}`) }}</span>
            </span>
          </label>
          <label :for="`${id}-${LOCAL}`" class="flex min-h-11 cursor-pointer items-start gap-3 rounded-lg px-1 py-2 hover:bg-raise-2">
            <input
              :id="`${id}-${LOCAL}`"
              type="radio"
              :name="`${id}-account`"
              :value="LOCAL"
              :checked="local"
              :disabled="busy"
              class="mt-1 size-4 shrink-0 accent-highlight"
              @change="chosen = LOCAL"
            />
            <span class="flex min-w-0 flex-col">
              <span class="text-sm font-medium">{{ t("newProto.local") }}</span>
              <span class="text-[13px] leading-snug text-mute">{{ t("newProto.localHint") }}</span>
            </span>
          </label>
        </fieldset>
        <ActionStatus v-if="state && state.status === 'failed'" :state="state" />
        <DialogFooter>
          <Button type="button" variant="ghost" @click="open = false">{{ t("newProto.cancel") }}</Button>
          <Button type="submit" :disabled="busy || name.trim() === ''">
            <LoaderCircle v-if="busy" class="animate-spin" />
            {{ t("newProto.create") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
