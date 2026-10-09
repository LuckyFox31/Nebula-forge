<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { Copy, LoaderCircle, Plus, UserRoundPlus, X } from "@lucide/vue";
import { toast } from "vue-sonner";
import { ALL_GUESTS } from "../../../shared/activity";
import { type Guest, hasLostAccess } from "../../../shared/guests";
import type { Proto } from "../../../shared/protos";
import ExtendGuestDialog from "@/components/guests/ExtendGuestDialog.vue";
import InviteGuestDialog from "@/components/guests/InviteGuestDialog.vue";
import LostAccessAlert from "@/components/guests/LostAccessAlert.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { guestEnd, guestEndRelative, guestStatus } from "@/lib/guests";
import { useActionsStore } from "@/stores/actions";
import { useGuestsStore } from "@/stores/guests";
import { useSessionStore } from "@/stores/session";

// The sharing of a Proto: its Guests, one more (a Guest already, or a new email), the setting
// "Require MFA of the Guests", and the URLs of its Previews to send them, since Nebula sends no email.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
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
// Its Guests whose access ended: they open none of its Previews until extended.
const lost = computed(() => own.value.filter((guest) => hasLostAccess(guest, now.value)));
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

const selectClass =
  "h-9 min-w-0 flex-1 rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30";
</script>

<template>
  <div class="grid grid-cols-1 gap-4 *:min-w-0 xl:grid-cols-[minmax(0,1fr)_24rem]">
    <div v-if="lost.length > 0" class="grid gap-2 xl:col-span-2">
      <LostAccessAlert v-for="guest in lost" :key="guest.email" :guest="guest" :now="now" @extend="extend(guest)" />
    </div>
    <div class="grid grid-cols-1 content-start gap-4">
      <Card class="gap-2 py-4 card-elevated">
        <CardHeader>
          <CardTitle>{{ t("sharing.guestsTitle", { proto: proto.name }) }}</CardTitle>
          <CardDescription>{{ t("sharing.guestsDescription") }}</CardDescription>
        </CardHeader>
        <CardContent>
          <p v-if="guests.error" class="text-sm text-destructive" role="alert">{{ guests.error }}</p>
          <div v-else-if="guests.view === null" class="grid gap-2">
            <Skeleton v-for="index in 2" :key="index" class="h-10 w-full" />
          </div>
          <p v-else-if="own.length === 0" class="py-6 text-center text-sm text-muted-foreground">{{ t("sharing.none") }}</p>
          <ul v-else class="divide-y">
            <li v-for="guest in own" :key="guest.email" class="flex items-center gap-3 py-2">
              <div class="min-w-0 flex-1">
                <p class="truncate font-medium">{{ guest.email }}</p>
                <p class="text-sm text-muted-foreground tabular-nums">
                  {{ guestEnd(guest, session.timezone) }}<template v-if="guest.expiresAt"> · {{ guestEndRelative(guest, now) }}</template>
                </p>
              </div>
              <StateBadge :state="guestStatus(guest, now)" :label="t(`guests.${guestStatus(guest, now)}`)" />
              <Button
                variant="ghost"
                size="icon-sm"
                class="text-destructive hover:text-destructive"
                :disabled="busy"
                :aria-label="t('sharing.removeFrom', { email: guest.email, proto: proto.name })"
                @click="takeOff(guest)"
              >
                <X />
              </Button>
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card class="gap-2 py-4 card-elevated">
        <CardHeader>
          <CardTitle>{{ t("sharing.urlsTitle") }}</CardTitle>
          <CardDescription>{{ t("sharing.urlsDescription") }}</CardDescription>
        </CardHeader>
        <CardContent>
          <p v-if="urls.length === 0" class="text-sm text-muted-foreground">{{ t("sharing.noPreview") }}</p>
          <ul v-else class="grid gap-2">
            <li v-for="url in urls" :key="url" class="flex items-center gap-2">
              <code class="min-w-0 flex-1 truncate rounded-md border bg-muted/40 px-3 py-1.5 font-mono text-sm">{{ url }}</code>
              <Button variant="outline" size="icon-sm" :aria-label="t('sharing.copy', { url })" @click="copy(url)">
                <Copy />
              </Button>
            </li>
          </ul>
          <Button v-if="urls.length > 1" variant="ghost" size="sm" class="mt-2" @click="copy(urls.join('\n'))">
            <Copy />
            {{ t("sharing.copyAll") }}
          </Button>
        </CardContent>
      </Card>
    </div>

    <div class="grid grid-cols-1 content-start gap-4">
      <Card class="gap-3 card-elevated">
        <CardHeader>
          <CardTitle class="flex items-center gap-2">
            <Plus class="size-4 text-muted-foreground" aria-hidden="true" />
            {{ t("sharing.addTitle") }}
          </CardTitle>
        </CardHeader>
        <CardContent class="grid grid-cols-1 gap-4">
          <form class="grid grid-cols-1 gap-2" @submit.prevent="add">
            <Label for="sharing-guest">{{ t("sharing.existing") }}</Label>
            <p v-if="guests.view && others.length === 0" class="text-sm text-muted-foreground">{{ t("sharing.noOtherGuest") }}</p>
            <div v-else class="flex gap-2">
              <select id="sharing-guest" v-model="adding" :class="selectClass" :disabled="guests.view === null">
                <option value="" disabled>{{ t("sharing.pickGuest") }}</option>
                <option v-for="guest in others" :key="guest.email" :value="guest.email">
                  {{ guestStatus(guest, now) === "expired" ? t("sharing.expiredOption", { email: guest.email }) : guest.email }}
                </option>
              </select>
              <Button type="submit" variant="outline" :disabled="busy || adding === ''">
                <LoaderCircle v-if="busy" class="animate-spin" />
                {{ t("sharing.add") }}
              </Button>
            </div>
          </form>
          <Button variant="secondary" class="w-fit" :disabled="guests.view === null" @click="inviting = true">
            <UserRoundPlus />
            {{ t("sharing.inviteNew") }}
          </Button>
        </CardContent>
      </Card>

      <Card class="gap-3 card-elevated">
        <CardHeader>
          <div class="flex items-center justify-between gap-3">
            <CardTitle>
              <Label for="sharing-mfa" class="text-base font-semibold">{{ t("sharing.mfaTitle") }}</Label>
            </CardTitle>
            <Switch id="sharing-mfa" :model-value="requireMfa" :disabled="busy || guests.view === null" @update:model-value="setMfa" />
          </div>
          <CardDescription>{{ t("sharing.mfaDescription") }}</CardDescription>
        </CardHeader>
      </Card>
    </div>

    <InviteGuestDialog v-model:open="inviting" :protos="[proto.name]" />
    <ExtendGuestDialog v-model:open="extending" :guest="chosen" />
  </div>
</template>
