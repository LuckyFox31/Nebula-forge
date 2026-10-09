<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { MemoryStick, ShieldQuestion, TriangleAlert } from "@lucide/vue";
import { type Guest, hasLostAccess } from "../../../shared/guests";
import { memoryAlert } from "../../../shared/protos";
import ExtendGuestDialog from "@/components/guests/ExtendGuestDialog.vue";
import LostAccessAlert from "@/components/guests/LostAccessAlert.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatRelative, formatShare } from "@/lib/format";
import { useGuestsStore } from "@/stores/guests";
import { useProtosStore } from "@/stores/protos";

// What needs the owner, shown only while something does: the requests to make a Proto a Privileged Proto (ADR 0030),
// decided on the page of each Proto, the Protos that reached their ceiling of memory, or nearly (ADR 0031), and the
// Guests whose access ended while they still have Protos.
const { t } = useI18n();
const guests = useGuestsStore();
const protos = useProtosStore();
const now = ref(Date.now());
const ticker = setInterval(() => (now.value = Date.now()), 60_000);
const extending = ref(false);
const chosen = ref<Guest | null>(null);
const lost = computed(() => (guests.view?.guests ?? []).filter((guest) => hasLostAccess(guest, now.value)));
const requests = computed(() => (protos.protos ?? []).filter((proto) => proto.privileged_request));
const full = computed(() => (protos.protos ?? []).filter((proto) => memoryAlert(proto.memory)));

function extend(guest: Guest) {
  chosen.value = guest;
  extending.value = true;
}

onMounted(() => void guests.load());
onUnmounted(() => clearInterval(ticker));
</script>

<template>
  <Card v-if="lost.length > 0 || requests.length > 0 || full.length > 0" class="gap-3 border-warning/40 card-elevated">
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
      <template v-if="full.length > 0">
        <p class="text-sm text-muted-foreground">{{ t("alerts.memoryLimits") }}</p>
        <RouterLink
          v-for="proto in full"
          :key="`memory-${proto.name}`"
          :to="{ name: 'proto', params: { name: proto.name } }"
          class="flex items-center gap-2 rounded-md border px-3 py-2 text-sm font-medium hover:bg-muted/60"
        >
          <MemoryStick class="size-4 shrink-0 text-warning" aria-hidden="true" />
          <span v-if="memoryAlert(proto.memory) === 'killed'">
            {{ t("alerts.memoryKilled", { name: proto.name, count: proto.memory!.oom_kills }, proto.memory!.oom_kills) }}
          </span>
          <span v-else>{{ t("alerts.memoryNear", { name: proto.name, share: formatShare(proto.memory!.used ?? 0, proto.memory!.limit ?? 1) }) }}</span>
        </RouterLink>
      </template>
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
