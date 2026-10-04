<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, UserRoundPlus } from "@lucide/vue";
import { ALL_GUESTS } from "../../../shared/activity";
import { type AccessLength, isEmail, normalizeEmail } from "../../../shared/guests";
import ActionStatus from "@/components/ActionStatus.vue";
import AccessLengthPicker from "@/components/guests/AccessLengthPicker.vue";
import ProtoPicker from "@/components/guests/ProtoPicker.vue";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActionsStore } from "@/stores/actions";
import { useGuestsStore } from "@/stores/guests";

// Invites an email on some Protos (those given ticked first), for a length counted from now. The
// email of the owner and what is no email are refused here, then by the server, whose refusal shows
// on its field.
const open = defineModel<boolean>("open", { required: true });
const props = defineProps<{ protos?: string[] }>();
const { t } = useI18n();
const actions = useActionsStore();
const guests = useGuestsStore();
const email = ref("");
const picked = ref<string[]>([]);
const length = ref<AccessLength | null>(null);
// Whether this dialog asked the action whose outcome shows.
const asked = ref(false);

watch(open, (value) => {
  if (!value) return;
  email.value = "";
  picked.value = [...(props.protos ?? [])];
  asked.value = false;
});

const state = computed(() => {
  const last = actions.states[ALL_GUESTS];
  return asked.value && last?.target.action === "guest-invite" ? last : undefined;
});
const busy = computed(() => actions.running(ALL_GUESTS));
const failedOn = computed(() => (state.value?.status === "failed" ? state.value.field : null));
const emailProblem = computed(() => {
  const value = normalizeEmail(email.value);
  if (value === "") return "";
  if (!isEmail(value)) return t("guests.invalidEmail");
  if (guests.view && value === normalizeEmail(guests.view.ownerEmail)) return t("guests.ownerEmail");
  return "";
});
const ready = computed(() => !busy.value && email.value.trim() !== "" && !emailProblem.value && picked.value.length > 0 && length.value !== null);

async function submit() {
  if (!ready.value) return;
  asked.value = true;
  const body = { email: email.value.trim(), protos: picked.value, length: length.value };
  if (await guests.run({ action: "guest-invite", proto: null, guest: normalizeEmail(email.value), protos: [...picked.value].sort() }, body)) {
    open.value = false;
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-lg">
      <form class="grid gap-4" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle>{{ t("guests.invite") }}</DialogTitle>
          <DialogDescription>{{ t("guests.inviteDescription") }}</DialogDescription>
        </DialogHeader>
        <div class="grid gap-2">
          <Label for="guest-email">{{ t("guests.email") }}</Label>
          <Input
            id="guest-email"
            v-model="email"
            type="email"
            inputmode="email"
            autocapitalize="none"
            autocomplete="off"
            spellcheck="false"
            :placeholder="t('guests.emailPlaceholder')"
            :aria-invalid="(emailProblem !== '' || failedOn === 'email') || undefined"
            required
          />
          <p v-if="emailProblem" class="text-sm text-destructive">{{ emailProblem }}</p>
        </div>
        <ProtoPicker id="guest-protos" v-model="picked" :invalid="failedOn === 'protos'" />
        <AccessLengthPicker id="guest-length" v-model="length" :invalid="failedOn === 'length'" />
        <ActionStatus v-if="state?.status === 'failed'" :state="state" />
        <DialogFooter>
          <Button type="button" variant="ghost" @click="open = false">{{ t("common.cancel") }}</Button>
          <Button type="submit" :disabled="!ready">
            <LoaderCircle v-if="busy" class="animate-spin" />
            <UserRoundPlus v-else />
            {{ t("guests.invite") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
