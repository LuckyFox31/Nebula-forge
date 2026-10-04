<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { TriangleAlert } from "@lucide/vue";
import { type Guest, hasLostAccess } from "../../../shared/guests";
import ExtendGuestDialog from "@/components/guests/ExtendGuestDialog.vue";
import LostAccessAlert from "@/components/guests/LostAccessAlert.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useGuestsStore } from "@/stores/guests";

// What needs the owner, shown only while something does: for now, the Guests whose access ended
// while they still have Protos.
const { t } = useI18n();
const guests = useGuestsStore();
const now = ref(Date.now());
const ticker = setInterval(() => (now.value = Date.now()), 60_000);
const extending = ref(false);
const chosen = ref<Guest | null>(null);
const lost = computed(() => (guests.view?.guests ?? []).filter((guest) => hasLostAccess(guest, now.value)));

function extend(guest: Guest) {
  chosen.value = guest;
  extending.value = true;
}

onMounted(() => void guests.load());
onUnmounted(() => clearInterval(ticker));
</script>

<template>
  <Card v-if="lost.length > 0" class="gap-3 border-warning/40 card-elevated">
    <CardHeader>
      <CardTitle class="flex items-center gap-2">
        <TriangleAlert class="size-4 text-warning" aria-hidden="true" />
        {{ t("alerts.title") }}
      </CardTitle>
      <CardDescription>
        {{ t("alerts.lostAccess") }}
        <RouterLink :to="{ name: 'guests' }" class="text-primary hover:underline">{{ t("alerts.seeGuests") }}</RouterLink>
      </CardDescription>
    </CardHeader>
    <CardContent class="grid gap-2">
      <LostAccessAlert v-for="guest in lost" :key="guest.email" :guest="guest" :now="now" @extend="extend(guest)" />
    </CardContent>
    <ExtendGuestDialog v-model:open="extending" :guest="chosen" />
  </Card>
</template>
