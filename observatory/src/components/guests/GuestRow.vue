<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { CalendarClock, Ellipsis, ListChecks, LockKeyhole, Trash2 } from "@lucide/vue";
import { type Guest, hasLostAccess } from "../../../shared/guests";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { guestStanding } from "@/lib/guest-timeline";
import { guestEndRelative, guestEndShort } from "@/lib/guests";

// A Guest in the list of the page Guests (Equinox, "Every Guest"): its initial, its email and, when its
// access ended while it still has Protos, what it no longer opens; its Protos, each leading to its tab
// Sharing, a lock on those that require MFA; the end of its access; its status; and its actions (extend
// the access, change the Protos, remove). On a phone only the email and the actions stay; the Protos
// leave below 1180 px, as in the mockup.
const props = defineProps<{
  guest: Guest;
  now: number;
  timeZone: string | null;
  /** The Protos whose Guests pass the second factor too. */
  mfa: Record<string, { requireMfa: boolean }>;
  busy: boolean;
}>();
defineEmits<{ extend: []; edit: []; remove: [] }>();
const { t } = useI18n();

const standing = computed(() => guestStanding(props.guest, props.now));
const lost = computed(() => hasLostAccess(props.guest, props.now));
/** The chip of each status. */
const CHIP = { active: "ok", soon: "warn", expired: "destructive" } as const;
const STANDING = { active: "guestsPage.standingActive", soon: "guestsPage.standingSoon", expired: "guestsPage.standingExpired" } as const;
const relative = computed(() => (props.guest.expiresAt === null ? t("guestsPage.permanent") : guestEndRelative(props.guest, props.now)));
</script>

<template>
  <li
    class="grid min-h-[72px] grid-cols-[minmax(0,1fr)_44px] items-center gap-2 border-t border-line py-2 md:grid-cols-[minmax(200px,1.3fr)_minmax(150px,1fr)_120px_44px] md:gap-4 xl:grid-cols-[minmax(220px,1.3fr)_minmax(180px,1.2fr)_minmax(150px,1fr)_120px_44px]"
  >
    <span class="flex min-w-0 items-center gap-3">
      <span
        class="grid size-10 flex-none place-items-center rounded-full bg-raise-2 font-display text-sm font-semibold"
        :class="standing === 'expired' ? 'text-faint' : 'text-ink'"
        aria-hidden="true"
      >
        {{ guest.email.charAt(0).toUpperCase() }}
      </span>
      <span class="flex min-w-0 flex-col gap-1">
        <span class="truncate text-[15px] font-medium" :title="guest.email">{{ guest.email }}</span>
        <span v-if="lost" class="text-xs text-warn">{{ t("guestsPage.lostAccess", { protos: guest.protos.join(", ") }) }}</span>
        <!-- On a phone, the end and the status go under the email: their columns are gone. -->
        <span class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-faint md:hidden">
          <Badge :variant="CHIP[standing]">{{ t(STANDING[standing]) }}</Badge>
          <span>{{ relative }}</span>
        </span>
      </span>
    </span>

    <span class="hidden flex-wrap gap-1.5 xl:flex">
      <span v-if="guest.protos.length === 0" class="text-sm text-faint">{{ t("guests.noProtoLeft") }}</span>
      <RouterLink
        v-for="name in guest.protos"
        :key="name"
        :to="{ name: 'proto-sharing', params: { name } }"
        :title="mfa[name]?.requireMfa ? t('guestsPage.protoMfa', { name }) : name"
        class="inline-flex h-7 items-center gap-1.5 rounded-lg bg-raise-2 px-2.5 text-[13px] leading-none font-medium text-ink no-underline hover:bg-nav-hover focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-highlight"
      >
        {{ name }}
        <template v-if="mfa[name]?.requireMfa">
          <LockKeyhole class="size-3.5 text-highlight" aria-hidden="true" />
          <span class="sr-only">({{ t("guestsPage.mfa") }})</span>
        </template>
      </RouterLink>
    </span>

    <span class="hidden flex-col gap-1 md:flex">
      <span class="text-sm">{{ guestEndShort(guest, timeZone, now) }}</span>
      <span class="eq-mono text-xs text-faint">{{ relative }}</span>
    </span>

    <span class="hidden md:block">
      <Badge :variant="CHIP[standing]">{{ t(STANDING[standing]) }}</Badge>
    </span>

    <span class="flex justify-end">
      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button variant="ghost" size="icon" class="max-md:size-11" :aria-label="t('guests.actionsFor', { email: guest.email })">
            <Ellipsis />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" class="w-56">
          <DropdownMenuItem :disabled="busy" @select="$emit('extend')">
            <CalendarClock />
            {{ t("guestsPage.extendAccess") }}
          </DropdownMenuItem>
          <DropdownMenuItem :disabled="busy" @select="$emit('edit')">
            <ListChecks />
            {{ t("guests.editProtos") }}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" :disabled="busy" @select="$emit('remove')">
            <Trash2 />
            {{ t("guestsPage.removeMenu") }}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </span>
  </li>
</template>
