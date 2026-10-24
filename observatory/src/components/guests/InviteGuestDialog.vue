<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useMediaQuery } from "@vueuse/core";
import { LoaderCircle } from "@lucide/vue";
import { ALL_GUESTS } from "../../../shared/activity";
import { type AccessLength, durationEnd, isEmail, normalizeEmail } from "../../../shared/guests";
import ActionStatus from "@/components/ActionStatus.vue";
import AccessLengthPicker from "@/components/guests/AccessLengthPicker.vue";
import ProtoPicker from "@/components/guests/ProtoPicker.vue";
import MonoLabel from "@/components/equinox/MonoLabel.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { formatAccessMoment, listOf } from "@/lib/guests";
import { useActionsStore } from "@/stores/actions";
import { useGuestsStore } from "@/stores/guests";
import { useSessionStore } from "@/stores/session";

// The panel that invites an email on some Protos (those given picked first), for a length counted from
// now (Equinox, Guests-invite): on the right on a computer, from the bottom on a phone. Before Invite,
// "In short" says the invitation in one sentence (who, which Protos, until when) and which of them
// require MFA. The email of the owner and what is no email are refused here, then by the server, whose
// refusal shows on its field.
const open = defineModel<boolean>("open", { required: true });
const props = defineProps<{ protos?: string[] }>();
const { t } = useI18n();
const actions = useActionsStore();
const guests = useGuestsStore();
const session = useSessionStore();
const wide = useMediaQuery("(min-width: 768px)");
const email = ref("");
const picked = ref<string[]>([]);
const length = ref<AccessLength | null>(null);
// Whether this panel asked the action whose outcome shows.
const asked = ref(false);
// The time the end is told from: when the panel opened, moved by each change of the length.
const now = ref(Date.now());

watch(open, (value) => {
  if (!value) return;
  email.value = "";
  picked.value = [...(props.protos ?? [])];
  asked.value = false;
  now.value = Date.now();
});
watch(length, () => (now.value = Date.now()));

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

/** The Protos picked, in alphabetical order, as the server stores them. */
const sortedPicks = computed(() => [...picked.value].sort());

/** The invitation in one sentence: who, which Protos, until when. */
const summary = computed(() => {
  const typed = normalizeEmail(email.value);
  const who = typed && !emailProblem.value ? typed : t("guestsPage.thisGuest");
  const protos = sortedPicks.value.length > 0 ? listOf(sortedPicks.value) : t("guestsPage.noProtoYet");
  const chosen = length.value;
  if (chosen === null) return t("guestsPage.summaryPending", { who, protos });
  const zone = session.timezone ?? "UTC";
  if ("until" in chosen) {
    // A time of the wall clock of Nebula: read as UTC, it formats as typed.
    return t("guestsPage.summaryUntil", { who, protos, end: formatAccessMoment(Date.parse(`${chosen.until}:00Z`), "UTC", now.value) });
  }
  const end = durationEnd(chosen.duration, now.value, zone);
  return end === null ? t("guestsPage.summaryForever", { who, protos }) : t("guestsPage.summaryUntil", { who, protos, end: formatAccessMoment(end, zone, now.value) });
});

/** The Protos picked whose Guests pass the second factor too. */
const withMfa = computed(() => sortedPicks.value.filter((name) => guests.view?.protos[name]?.requireMfa === true));

async function submit() {
  if (!ready.value) return;
  asked.value = true;
  const body = { email: email.value.trim(), protos: picked.value, length: length.value };
  if (await guests.run({ action: "guest-invite", proto: null, guest: normalizeEmail(email.value), protos: sortedPicks.value }, body)) {
    open.value = false;
  }
}
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent
      :side="wide ? 'right' : 'bottom'"
      class="gap-0 overflow-y-auto border-0 p-0"
      :class="wide ? 'w-full sm:max-w-[460px]' : 'max-h-[92dvh] rounded-t-[24px]'"
    >
      <form class="flex min-h-full flex-col gap-5 p-4 pb-[calc(env(safe-area-inset-bottom)+2rem)] md:p-7" @submit.prevent="submit">
        <div class="flex min-h-9 items-center pr-10">
          <SheetTitle class="font-display text-2xl leading-none font-semibold tracking-[-0.02em]">{{ t("guests.invite") }}</SheetTitle>
        </div>
        <SheetDescription class="text-sm leading-normal text-mute">{{ t("guests.inviteDescription") }}</SheetDescription>

        <div class="flex flex-col gap-2">
          <MonoLabel as="label" for="guest-email">{{ t("guests.email") }}</MonoLabel>
          <Input
            id="guest-email"
            v-model="email"
            type="email"
            inputmode="email"
            autocapitalize="none"
            autocomplete="off"
            spellcheck="false"
            class="h-11 text-[15px]"
            :placeholder="t('guests.emailPlaceholder')"
            :aria-invalid="emailProblem !== '' || failedOn === 'email' || undefined"
            :aria-describedby="emailProblem ? 'guest-email-problem' : undefined"
            required
          />
          <p v-if="emailProblem" id="guest-email-problem" role="alert" class="text-[13px] text-bad">{{ emailProblem }}</p>
        </div>

        <ProtoPicker id="guest-protos" v-model="picked" :invalid="failedOn === 'protos'" />
        <AccessLengthPicker id="guest-length" v-model="length" :invalid="failedOn === 'length'" />

        <div class="flex flex-col gap-2.5 rounded-[14px] bg-raise-2 p-4" aria-live="polite">
          <MonoLabel>{{ t("guestsPage.inShort") }}</MonoLabel>
          <p class="font-display text-base leading-[1.45] font-medium break-words">{{ summary }}</p>
          <p v-if="withMfa.length" class="text-[13px] text-mute">{{ t("guestsPage.mfaNote", { protos: listOf(withMfa) }, withMfa.length) }}</p>
        </div>

        <ActionStatus v-if="state?.status === 'failed'" :state="state" />

        <div class="mt-auto flex gap-2">
          <Button type="button" variant="outline" class="h-12" @click="open = false">{{ t("common.cancel") }}</Button>
          <Button type="submit" class="h-12 flex-1 text-[15px]" :disabled="!ready">
            <LoaderCircle v-if="busy" class="animate-spin" />
            {{ t("guestsPage.send") }}
          </Button>
        </div>
      </form>
    </SheetContent>
  </Sheet>
</template>
