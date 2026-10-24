<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { Plus, Search, Trash2 } from "@lucide/vue";
import { ALL_GUESTS } from "../../shared/activity";
import { type Guest, isActive } from "../../shared/guests";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { MonoLabel, SectionHeader } from "@/components/equinox";
import ExtendGuestDialog from "@/components/guests/ExtendGuestDialog.vue";
import GuestProtosDialog from "@/components/guests/GuestProtosDialog.vue";
import GuestRow from "@/components/guests/GuestRow.vue";
import GuestsTimeline from "@/components/guests/GuestsTimeline.vue";
import InviteGuestDialog from "@/components/guests/InviteGuestDialog.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { filterCounts, GUEST_FILTERS, type GuestFilter, matchesFilter } from "@/lib/guest-timeline";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";
import { useGuestsStore } from "@/stores/guests";
import { useSessionStore } from "@/stores/session";

// The Guests (Equinox, Guests): who opens the Previews of which Protos, until when. A headline counts
// them and those with access; "The next 30 days" draws each access on a timeline, its last day apart;
// "Every Guest" lists them, filtered by how their access stands and by the search, each with its
// actions (extend the access, change the Protos, remove). Invite a Guest opens the panel that sums the
// invitation up before it is sent. Everything is computed from the state file of the Guests.
const { t } = useI18n();
const guests = useGuestsStore();
const actions = useActionsStore();
const session = useSessionStore();
const busy = computed(() => actions.running(ALL_GUESTS));
const query = ref("");
const filter = ref<GuestFilter>("all");
const inviting = ref(false);
const extending = ref(false);
const editing = ref(false);
const removing = ref(false);
const chosen = ref<Guest | null>(null);
// The time the statuses are told at: moved on every minute, so that an access ends on the page too.
const now = ref(Date.now());
const ticker = setInterval(() => (now.value = Date.now()), 60_000);

const all = computed(() => guests.view?.guests ?? []);
const withAccess = computed(() => all.value.filter((guest) => isActive(guest, now.value)).length);
const counts = computed(() => filterCounts(all.value, now.value));
const zone = computed(() => session.timezone ?? "UTC");

/** The Guests of the list: those of the filter whose email or Protos hold the search. */
const shown = computed(() => {
  const needle = query.value.trim().toLowerCase();
  return all.value.filter(
    (guest) => matchesFilter(guest, filter.value, now.value) && (!needle || `${guest.email} ${guest.protos.join(" ")}`.toLowerCase().includes(needle)),
  );
});

const FILTER_LABELS: Record<GuestFilter, string> = {
  all: "guestsPage.filterAll",
  active: "guestsPage.filterActive",
  soon: "guestsPage.filterSoon",
  expired: "guestsPage.filterExpired",
};

/** A segment cannot be unpressed: the filter stays chosen. */
function chooseFilter(value: unknown) {
  if (typeof value === "string" && (GUEST_FILTERS as readonly string[]).includes(value)) filter.value = value as GuestFilter;
}

const dialogs = { extend: extending, edit: editing, remove: removing };

/** Opens a dialog on the Guest of a row. */
function open(dialog: keyof typeof dialogs, guest: Guest) {
  chosen.value = guest;
  dialogs[dialog].value = true;
}

async function remove() {
  if (chosen.value && (await guests.run({ action: "guest-remove", proto: null, guest: chosen.value.email }))) removing.value = false;
}

onMounted(() => {
  now.value = Date.now();
  void guests.load();
});
onUnmounted(() => clearInterval(ticker));
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-6 pb-16 md:gap-9">
    <header class="flex flex-wrap items-end gap-5">
      <div class="flex max-w-[780px] min-w-0 flex-col gap-3">
        <MonoLabel>{{ t("guestsPage.eyebrow") }}</MonoLabel>
        <h1 class="m-0 font-display text-[38px] leading-none font-semibold tracking-[-0.035em] md:text-[56px]">
          <template v-if="guests.view === null">{{ t("guests.title") }}</template>
          <template v-else>
            {{ t("guestsPage.headlineCount", { n: all.length }, all.length) }}
            <span v-if="all.length > 0" class="text-highlight">{{ t("guestsPage.headlineAccess", { n: withAccess }, withAccess) }}</span>
          </template>
        </h1>
        <p class="m-0 text-[15px] leading-normal text-mute">{{ t("guests.description") }}</p>
      </div>
      <div class="flex w-full flex-wrap gap-2.5 md:ml-auto md:w-auto">
        <label class="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-lg px-3 text-mute shadow-[inset_0_0_0_1px_var(--line)] focus-within:outline-2 focus-within:outline-highlight max-md:h-11 md:min-w-[220px]">
          <Search class="size-4 shrink-0" aria-hidden="true" />
          <input
            v-model="query"
            type="search"
            class="min-w-0 flex-1 border-0 bg-transparent text-sm text-ink outline-none placeholder:text-mute"
            :placeholder="t('guests.filter')"
            :aria-label="t('guests.filter')"
          />
        </label>
        <Button class="max-md:h-11" :disabled="guests.view === null" @click="inviting = true">
          <Plus aria-hidden="true" />
          {{ t("guests.invite") }}
        </Button>
      </div>
    </header>
    <p v-if="guests.error" class="text-sm text-bad" role="alert">{{ guests.error }}</p>

    <div v-if="guests.view === null && !guests.error" class="flex flex-col gap-3" aria-hidden="true">
      <Skeleton v-for="index in 4" :key="index" class="h-14 w-full" />
    </div>

    <section v-else-if="guests.view && all.length === 0" class="flex flex-col items-center gap-4 rounded-card bg-raise px-5 py-12 text-center">
      <component :is="ICONS.guest" class="size-10 text-mute" aria-hidden="true" />
      <p class="max-w-md text-sm text-mute">{{ t("guests.empty") }}</p>
      <Button @click="inviting = true">
        <Plus aria-hidden="true" />
        {{ t("guests.invite") }}
      </Button>
    </section>

    <template v-else-if="guests.view">
      <section class="flex flex-col gap-4" aria-labelledby="guests-timeline">
        <SectionHeader id="guests-timeline" :index="1" :title="t('guestsPage.timeline')">
          <template #action>
            <span class="flex flex-wrap gap-3.5 font-mono text-[11px] leading-none font-medium text-faint" aria-hidden="true">
              <span class="inline-flex items-center gap-1.5"><span class="size-2.5 bg-sky-3" />{{ t("guestsPage.legendAccess") }}</span>
              <span class="inline-flex items-center gap-1.5"><span class="size-2.5 bg-warn" />{{ t("guestsPage.legendLast") }}</span>
              <span class="inline-flex items-center gap-1.5"><span class="size-2.5 bg-sky-2 opacity-50" />{{ t("guestsPage.legendPermanent") }}</span>
            </span>
          </template>
        </SectionHeader>
        <GuestsTimeline :guests="all" :now="now" :time-zone="zone" />
      </section>

      <section class="flex flex-col gap-4" aria-labelledby="guests-list">
        <SectionHeader id="guests-list" :index="2" :title="t('guestsPage.list')">
          <template #action>
            <ToggleGroup type="single" class="flex-wrap justify-start" :model-value="filter" :aria-label="t('guestsPage.show')" @update:model-value="chooseFilter">
              <ToggleGroupItem v-for="name in GUEST_FILTERS" :key="name" :value="name" class="max-md:h-11">
                {{ t(FILTER_LABELS[name]) }}
                <span class="font-mono text-[11px] opacity-80">{{ counts[name] }}</span>
              </ToggleGroupItem>
            </ToggleGroup>
          </template>
        </SectionHeader>
        <ul role="list" class="border-b border-line">
          <li v-if="shown.length === 0" class="border-t border-line py-8 text-center text-sm text-mute">{{ t("guests.noMatch") }}</li>
          <GuestRow
            v-for="guest in shown"
            :key="guest.email"
            :guest="guest"
            :now="now"
            :time-zone="session.timezone"
            :mfa="guests.view.protos"
            :busy="busy"
            @extend="open('extend', guest)"
            @edit="open('edit', guest)"
            @remove="open('remove', guest)"
          />
        </ul>
        <div class="flex flex-wrap justify-between gap-2 text-[13px] text-faint">
          <p>{{ t("guests.owner", { email: guests.view.ownerEmail }) }} {{ t("guests.sync") }}</p>
          <p class="eq-mono shrink-0 text-xs">{{ t("guests.count", { n: all.length }, all.length) }}</p>
        </div>
      </section>
    </template>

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
