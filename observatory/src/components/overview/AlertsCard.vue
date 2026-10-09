<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ShieldQuestion, TriangleAlert } from "@lucide/vue";
import { type Guest, hasLostAccess } from "../../../shared/guests";
import ExtendGuestDialog from "@/components/guests/ExtendGuestDialog.vue";
import LostAccessAlert from "@/components/guests/LostAccessAlert.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatRelative } from "@/lib/format";
import { useGuestsStore } from "@/stores/guests";
import { useProtosStore } from "@/stores/protos";

// What needs the owner, shown only while something does: the requests to make a Proto a Privileged Proto (ADR 0030),
// decided on the page of each Proto, and the Guests whose access ended while they still have Protos.
const { t } = useI18n();
const guests = useGuestsStore();
const protos = useProtosStore();
const now = ref(Date.now());
const ticker = setInterval(() => (now.value = Date.now()), 60_000);
const extending = ref(false);
const chosen = ref<Guest | null>(null);
const lost = computed(() => (guests.view?.guests ?? []).filter((guest) => hasLostAccess(guest, now.value)));
const requests = computed(() => (protos.protos ?? []).filter((proto) => proto.privileged_request));

function extend(guest: Guest) {
  chosen.value = guest;
  extending.value = true;
}

onMounted(() => void guests.load());
onUnmounted(() => clearInterval(ticker));
</script>

<template>
  <Card v-if="lost.length > 0 || requests.length > 0" class="gap-3 border-warning/40 card-elevated">
    <CardHeader>
      <CardTitle class="flex items-center gap-2">
        <TriangleAlert class="size-4 text-warning" aria-hidden="true" />
        {{ t("alerts.title") }}
      </CardTitle>
      <CardDescription v-if="requests.length > 0">{{ t("alerts.privilegeRequests") }}</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-2">
      <RouterLink
        v-for="proto in requests"
        :key="proto.name"
        :to="{ name: 'proto', params: { name: proto.name } }"
        class="grid gap-0.5 rounded-md border px-3 py-2 text-sm hover:bg-muted/60"
      >
        <span class="flex items-center gap-2 font-medium">
          <ShieldQuestion class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          {{ t("alerts.privilegeRequest", { name: proto.name }) }}
        </span>
        <span class="break-words text-muted-foreground">{{ proto.privileged_request!.reason }}</span>
        <span class="text-xs text-muted-foreground">
          {{ t(`activity.origins.${proto.privileged_request!.origin}`) }} · {{ formatRelative(Date.parse(proto.privileged_request!.at), now) }}
        </span>
      </RouterLink>
      <template v-if="lost.length > 0">
        <p class="text-sm text-muted-foreground">
          {{ t("alerts.lostAccess") }}
          <RouterLink :to="{ name: 'guests' }" class="text-primary hover:underline">{{ t("alerts.seeGuests") }}</RouterLink>
        </p>
        <LostAccessAlert v-for="guest in lost" :key="guest.email" :guest="guest" :now="now" @extend="extend(guest)" />
      </template>
    </CardContent>
    <ExtendGuestDialog v-model:open="extending" :guest="chosen" />
  </Card>
</template>
