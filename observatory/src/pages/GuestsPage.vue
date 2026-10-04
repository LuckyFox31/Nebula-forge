<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { CalendarClock, Ellipsis, ListChecks, RefreshCw, Search, Trash2, UserRoundPlus } from "@lucide/vue";
import { ALL_GUESTS } from "../../shared/activity";
import type { Guest } from "../../shared/guests";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import ExtendGuestDialog from "@/components/guests/ExtendGuestDialog.vue";
import GuestProtos from "@/components/guests/GuestProtos.vue";
import GuestProtosDialog from "@/components/guests/GuestProtosDialog.vue";
import InviteGuestDialog from "@/components/guests/InviteGuestDialog.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { guestEnd, guestEndRelative, guestStatus } from "@/lib/guests";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";
import { useGuestsStore } from "@/stores/guests";
import { useSessionStore } from "@/stores/session";

// The Guests: who opens the Previews of which Protos, until when. Invite one, then extend its access,
// change its Protos or remove it from its row.
const { t } = useI18n();
const guests = useGuestsStore();
const actions = useActionsStore();
const session = useSessionStore();
const busy = computed(() => actions.running(ALL_GUESTS));
const filter = ref("");
const inviting = ref(false);
const extending = ref(false);
const editing = ref(false);
const removing = ref(false);
const chosen = ref<Guest | null>(null);
// The time the statuses are told at: moved on every minute, so that an access ends on the page too.
const now = ref(Date.now());
const ticker = setInterval(() => (now.value = Date.now()), 60_000);

const shown = computed(() => {
  const needle = filter.value.trim().toLowerCase();
  return (guests.view?.guests ?? []).filter((guest) => !needle || `${guest.email} ${guest.protos.join(" ")}`.toLowerCase().includes(needle));
});

const dialogs = { extend: extending, edit: editing, remove: removing };

/** Opens a dialog on the Guest of a row. */
function open(dialog: keyof typeof dialogs, guest: Guest) {
  chosen.value = guest;
  dialogs[dialog].value = true;
}

async function remove() {
  if (chosen.value && (await guests.run({ action: "guest-remove", proto: null, guest: chosen.value.email }))) removing.value = false;
}

async function refresh() {
  now.value = Date.now();
  await guests.load();
}

onMounted(refresh);
onUnmounted(() => clearInterval(ticker));
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div class="grid max-w-3xl gap-0.5">
        <h1 class="text-2xl font-semibold tracking-tight">{{ t("guests.title") }}</h1>
        <p class="text-sm text-muted-foreground">{{ t("guests.description") }}</p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <div class="relative">
          <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input v-model="filter" type="search" :aria-label="t('guests.filter')" :placeholder="t('guests.filter')" class="w-56 pl-8" />
        </div>
        <Button variant="outline" :disabled="guests.loading" @click="refresh">
          <RefreshCw :class="{ 'animate-spin': guests.loading }" />
          {{ t("common.refresh") }}
        </Button>
        <Button :disabled="guests.view === null" @click="inviting = true">
          <UserRoundPlus />
          {{ t("guests.invite") }}
        </Button>
      </div>
    </div>
    <p v-if="guests.error" class="text-sm text-destructive" role="alert">{{ guests.error }}</p>

    <Card v-if="guests.view === null && !guests.error" class="gap-3 p-4 card-elevated">
      <Skeleton v-for="index in 4" :key="index" class="h-9 w-full" />
    </Card>
    <Card v-else-if="guests.view?.guests.length === 0" class="items-center gap-3 py-12 text-center card-elevated">
      <component :is="ICONS.guest" class="size-10 text-muted-foreground" aria-hidden="true" />
      <p class="max-w-md text-sm text-muted-foreground">{{ t("guests.empty") }}</p>
      <Button size="sm" @click="inviting = true">
        <UserRoundPlus />
        {{ t("guests.invite") }}
      </Button>
    </Card>
    <Card v-else-if="guests.view" class="py-2 card-elevated">
      <CardContent class="px-2">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{{ t("guests.email") }}</TableHead>
              <TableHead class="hidden md:table-cell">{{ t("guests.protos") }}</TableHead>
              <TableHead>{{ t("guests.expires") }}</TableHead>
              <TableHead class="hidden md:table-cell">{{ t("guests.status") }}</TableHead>
              <TableHead class="w-12"><span class="sr-only">{{ t("common.actions") }}</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow v-if="shown.length === 0">
              <TableCell colspan="5" class="py-8 text-center text-muted-foreground">{{ t("guests.noMatch") }}</TableCell>
            </TableRow>
            <TableRow v-for="guest in shown" :key="guest.email">
              <!-- On a phone, its Protos and its status go under the email: the row fits the screen. -->
              <TableCell class="max-w-48 whitespace-normal sm:max-w-none">
                <p class="font-medium wrap-anywhere">{{ guest.email }}</p>
                <div class="mt-1.5 flex flex-wrap items-center gap-1 md:hidden">
                  <StateBadge :state="guestStatus(guest, now)" :label="t(`guests.${guestStatus(guest, now)}`)" />
                  <GuestProtos :protos="guest.protos" />
                </div>
              </TableCell>
              <TableCell class="hidden whitespace-normal md:table-cell">
                <div class="flex min-w-32 flex-wrap gap-1">
                  <GuestProtos :protos="guest.protos" />
                </div>
              </TableCell>
              <TableCell class="align-top tabular-nums whitespace-normal md:align-middle md:whitespace-nowrap">
                {{ guestEnd(guest, session.timezone) }}
                <span v-if="guest.expiresAt" class="block text-xs text-muted-foreground">{{ guestEndRelative(guest, now) }}</span>
              </TableCell>
              <TableCell class="hidden md:table-cell">
                <StateBadge :state="guestStatus(guest, now)" :label="t(`guests.${guestStatus(guest, now)}`)" />
              </TableCell>
              <TableCell class="text-right">
                <DropdownMenu>
                  <DropdownMenuTrigger as-child>
                    <Button variant="ghost" size="icon-sm" :aria-label="t('guests.actionsFor', { email: guest.email })">
                      <Ellipsis />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem :disabled="busy" @select="open('extend', guest)">
                      <CalendarClock />
                      {{ t("guests.extend") }}
                    </DropdownMenuItem>
                    <DropdownMenuItem :disabled="busy" @select="open('edit', guest)">
                      <ListChecks />
                      {{ t("guests.editProtos") }}
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem variant="destructive" :disabled="busy" @select="open('remove', guest)">
                      <Trash2 />
                      {{ t("guests.remove") }}
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </CardContent>
    </Card>
    <div v-if="guests.view" class="grid gap-1 text-xs text-muted-foreground sm:flex sm:justify-between">
      <p>{{ t("guests.owner", { email: guests.view.ownerEmail }) }} {{ t("guests.sync") }}</p>
      <p class="shrink-0 tabular-nums sm:text-right">{{ t("guests.count", { n: guests.view.guests.length }, guests.view.guests.length) }}</p>
    </div>

    <InviteGuestDialog v-model:open="inviting" />
    <ExtendGuestDialog v-model:open="extending" :guest="chosen" />
    <GuestProtosDialog v-model:open="editing" :guest="chosen" />
    <ConfirmDialog
      v-model:open="removing"
      destructive
      :title="t('guests.removeTitle', { email: chosen?.email ?? '' })"
      :description="t('guests.removeDescription')"
      :confirm="t('guests.remove')"
      :busy="busy"
      @confirm="remove"
    >
      <template #icon><Trash2 /></template>
    </ConfirmDialog>
  </div>
</template>
