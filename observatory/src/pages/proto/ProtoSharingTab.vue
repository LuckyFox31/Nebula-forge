<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, useId } from "vue";
import { useI18n } from "vue-i18n";
import { CalendarClock, Copy, LoaderCircle, X } from "@lucide/vue";
import { toast } from "vue-sonner";
import { ALL_GUESTS } from "../../../shared/activity";
import type { Guest } from "../../../shared/guests";
import type { Proto } from "../../../shared/protos";
import ExtendGuestDialog from "@/components/guests/ExtendGuestDialog.vue";
import InviteGuestDialog from "@/components/guests/InviteGuestDialog.vue";
import MonoLabel from "@/components/equinox/MonoLabel.vue";
import SideCard from "@/components/proto-page/SideCard.vue";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { currentLocale } from "@/i18n";
import { guestStatus } from "@/lib/guests";
import { type GuestTerm, guestTerm, otherProtos } from "@/lib/proto-data-tabs";
import { useActionsStore } from "@/stores/actions";
import { useGuestsStore } from "@/stores/guests";
import { useSessionStore } from "@/stores/session";

// The sharing of a Proto (spec #195, mockup Proto-sharing): its Guests, each with the other Protos it opens and the term
// of its access (until a day, permanent, or ended: then Extend), taken off with ×; one more under them (a Guest already,
// or a new email). Beside them, "Require MFA" of its Guests, and the URLs of its Previews to send them, since Nebula
// sends no email.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const id = useId();
const guests = useGuestsStore();
const actions = useActionsStore();
const session = useSessionStore();
const busy = computed(() => actions.running(ALL_GUESTS));
const inviting = ref(false);
const adding = ref("");
const now = ref(Date.now());
const ticker = setInterval(() => (now.value = Date.now()), 60_000);

const all = computed(() => guests.view?.guests ?? []);
const own = computed(() => all.value.filter((guest) => guest.protos.includes(props.proto.name)));
const others = computed(() => all.value.filter((guest) => !guest.protos.includes(props.proto.name)));
const extending = ref(false);
const chosen = ref<Guest | null>(null);
const requireMfa = computed(() => guests.view?.protos[props.proto.name]?.requireMfa === true);
const urls = computed(() => props.proto.previews.map((preview) => preview.url));

function withProtos(guest: Guest, protos: string[]) {
  const sorted = [...new Set(protos)].sort();
  return guests.run({ action: "guest-protos", proto: null, guest: guest.email, protos: sorted }, { protos: sorted });
}

async function add() {
  const guest = others.value.find((candidate) => candidate.email === adding.value);
  if (guest && (await withProtos(guest, [...guest.protos, props.proto.name]))) adding.value = "";
}

function takeOff(guest: Guest) {
  void withProtos(guest, guest.protos.filter((name) => name !== props.proto.name));
}

function extend(guest: Guest) {
  chosen.value = guest;
  extending.value = true;
}

function setMfa(on: boolean) {
  void guests.run({ action: on ? "sharing-mfa-on" : "sharing-mfa-off", proto: props.proto.name }, { requireMfa: on });
}

/** A day of the end of an access, in the time zone of Nebula: "30 Oct", with the year when it is not this one. */
function dayOf(at: number): string {
  const timeZone = session.timezone ?? "UTC";
  const year = (instant: number) => new Date(instant).toLocaleString("en", { year: "numeric", timeZone });
  return new Date(at).toLocaleDateString(currentLocale(), {
    day: "numeric",
    month: "short",
    year: year(at) === year(now.value) ? undefined : "numeric",
    timeZone,
  });
}

/** The chip of the term of an access. */
function chip(term: GuestTerm): { label: string; variant: "ok" | "outline" | "destructive" } {
  if (term.kind === "permanent") return { label: t("sharing.permanent"), variant: "outline" };
  if (term.kind === "until") return { label: t("sharing.until", { day: dayOf(term.at) }), variant: "ok" };
  return { label: t("sharing.ended", { day: dayOf(term.at) }), variant: "destructive" };
}

/** The line under the email: the other Protos the Guest opens, or this one alone. */
function alsoLine(guest: Guest): string {
  const names = otherProtos(guest, props.proto.name);
  return names.length > 0 ? t("sharing.alsoOn", { protos: names.join(", ") }) : t("sharing.only", { proto: props.proto.name });
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(t("sharing.copied"));
  } catch {
    // The browser may refuse the clipboard: the URL stays readable to copy by hand.
  }
}

onMounted(() => void guests.load());
onUnmounted(() => clearInterval(ticker));

/** The field of the form: raised, as the inputs of Equinox. */
const selectClass =
  "h-10 min-w-0 flex-[1_1_220px] rounded-md bg-raise-2 px-3 text-sm text-ink shadow-[inset_0_0_0_1px_var(--line)] outline-none focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-highlight disabled:opacity-50 max-md:h-11";
</script>

<template>
  <div>
    <!-- One root: the tab is the child of a page transition. -->
    <TabColumns>
      <TabSection :id="`${id}-guests`" :title="t('sharing.guestsTitle', { proto: proto.name })">
        <template #meta><span class="max-md:hidden">{{ t("sharing.guestsDescription") }}</span></template>
        <p v-if="guests.error" class="m-0 text-sm text-bad" role="alert">{{ guests.error }}</p>
        <div v-else-if="guests.view === null" class="grid gap-2"><Skeleton v-for="index in 2" :key="index" class="h-13 w-full" /></div>
        <p v-else-if="own.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">{{ t("sharing.none") }}</p>
        <ul v-else class="m-0 list-none border-b border-line p-0">
          <li v-for="guest in own" :key="guest.email" class="flex min-h-13 flex-wrap items-center gap-x-3.5 gap-y-2 border-t border-line py-2.5">
            <span
              class="grid size-9 flex-none place-items-center rounded-full bg-raise-2 font-display text-[13px] font-semibold"
              :class="guestStatus(guest, now) === 'expired' ? 'text-faint' : 'text-ink'"
              aria-hidden="true"
            >
              {{ guest.email.charAt(0).toUpperCase() }}
            </span>
            <span class="flex min-w-0 flex-[1_1_200px] flex-col gap-1">
              <span class="truncate text-sm font-medium" :title="guest.email">{{ guest.email }}</span>
              <span class="text-xs text-faint">{{ alsoLine(guest) }}</span>
            </span>
            <Badge :variant="chip(guestTerm(guest, now)).variant">{{ chip(guestTerm(guest, now)).label }}</Badge>
            <Button
              v-if="guestStatus(guest, now) === 'expired'"
              variant="outline"
              size="sm"
              class="max-md:h-11"
              :disabled="busy"
              :aria-label="t('guests.extendOne', { email: guest.email })"
              @click="extend(guest)"
            >
              <CalendarClock />
              {{ t("guests.extend") }}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              class="hover:text-bad max-md:size-11"
              :disabled="busy"
              :aria-label="t('sharing.removeFrom', { email: guest.email, proto: proto.name })"
              @click="takeOff(guest)"
            >
              <X />
            </Button>
          </li>
        </ul>

        <form v-if="guests.view" class="flex flex-wrap items-center gap-2" @submit.prevent="add">
          <MonoLabel as="label" :for="others.length > 0 ? `${id}-guest` : undefined" class="mr-1">{{ t("sharing.shareWith") }}</MonoLabel>
          <template v-if="others.length > 0">
            <select :id="`${id}-guest`" v-model="adding" :class="selectClass">
              <option value="" disabled>{{ t("sharing.pickGuest") }}</option>
              <option v-for="guest in others" :key="guest.email" :value="guest.email">
                {{ guestStatus(guest, now) === "expired" ? t("sharing.expiredOption", { email: guest.email }) : guest.email }}
              </option>
            </select>
            <Button type="submit" variant="outline" class="max-md:h-11" :disabled="busy || adding === ''">
              <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
              {{ t("sharing.add") }}
            </Button>
          </template>
          <span v-else class="text-sm text-mute">{{ t("sharing.noOtherGuest") }}</span>
          <Button type="button" class="ml-auto max-md:h-11" @click="inviting = true">{{ t("sharing.inviteNew") }}</Button>
        </form>
      </TabSection>

      <template #aside>
        <SideCard :id="`${id}-mfa`" :title="t('sharing.mfaTitle')">
          <template #aside>
            <Switch
              :model-value="requireMfa"
              :disabled="busy || guests.view === null"
              :aria-label="t('sharing.mfaLabel', { proto: proto.name })"
              @update:model-value="setMfa"
            />
          </template>
          <p class="m-0 text-[13px] leading-normal text-mute">{{ t("sharing.mfaDescription") }}</p>
        </SideCard>

        <SideCard :id="`${id}-urls`" :title="t('sharing.urlsTitle')">
          <template v-if="urls.length > 0" #aside>
            <Button variant="outline" size="sm" class="h-8 max-md:h-11" @click="copy(urls.join('\n'))">{{ t("sharing.copyAll") }}</Button>
          </template>
          <p class="m-0 text-[13px] text-mute">{{ t("sharing.urlsDescription") }}</p>
          <p v-if="urls.length === 0" class="m-0 text-sm text-mute">{{ t("sharing.noPreview") }}</p>
          <ul v-else class="m-0 grid list-none gap-2 p-0">
            <li v-for="url in urls" :key="url" class="flex items-center gap-2 rounded-md bg-raise-2 py-1 pr-1 pl-3">
              <span class="eq-mono min-w-0 flex-1 truncate" :title="url">{{ url }}</span>
              <Button variant="ghost" size="icon" class="max-md:size-11" :aria-label="t('sharing.copy', { url })" @click="copy(url)">
                <Copy />
              </Button>
            </li>
          </ul>
        </SideCard>
      </template>
    </TabColumns>

    <InviteGuestDialog v-model:open="inviting" :protos="[proto.name]" />
    <ExtendGuestDialog v-model:open="extending" :guest="chosen" />
  </div>
</template>
