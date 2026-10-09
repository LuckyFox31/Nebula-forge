<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ArrowRight, MemoryStick, ShieldQuestion, TriangleAlert } from "@lucide/vue";
import { type Guest, hasLostAccess } from "../../../shared/guests";
import { memoryAlert } from "../../../shared/protos";
import AlertItem from "@/components/AlertItem.vue";
import ExtendGuestDialog from "@/components/guests/ExtendGuestDialog.vue";
import LostAccessAlert from "@/components/guests/LostAccessAlert.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatMoment, formatRelative, formatShare } from "@/lib/format";
import { useGuestsStore } from "@/stores/guests";
import { useProtosStore } from "@/stores/protos";

// What needs the owner, shown only while something does, grouped by nature: the requests to make a Proto a
// Privileged Proto (ADR 0030), decided on the page of each Proto, the Protos that reached their ceiling of
// memory, or nearly (ADR 0032), and the Guests whose access ended while they still have Protos.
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
const count = computed(() => lost.value.length + requests.value.length + full.value.length);

function extend(guest: Guest) {
  chosen.value = guest;
  extending.value = true;
}

onMounted(() => void guests.load());
onUnmounted(() => clearInterval(ticker));
</script>

<template>
  <Card v-if="count > 0" class="gap-4 border-warning/40 card-elevated" role="region" aria-labelledby="alerts-title">
    <CardHeader>
      <CardTitle id="alerts-title" class="flex items-center gap-2">
        <TriangleAlert class="size-4 text-warning" aria-hidden="true" />
        {{ t("alerts.title") }}
        <Badge variant="outline" class="border-warning/50 font-normal text-warning tabular-nums">{{ count }}</Badge>
      </CardTitle>
    </CardHeader>
    <CardContent class="grid gap-5">
      <section v-if="requests.length > 0" class="grid gap-2" aria-labelledby="alerts-privileged">
        <div class="grid gap-0.5">
          <h3 id="alerts-privileged" class="text-sm font-medium">{{ t("alerts.groups.privileged") }}</h3>
          <p class="text-sm text-muted-foreground">{{ t("alerts.privilegeRequests") }}</p>
        </div>
        <AlertItem v-for="proto in requests" :key="proto.name" :icon="ShieldQuestion" tone="primary">
          <template #title>{{ t("alerts.privilegeRequest", { name: proto.name }) }}</template>
          <blockquote class="border-l-2 pl-3 text-sm wrap-anywhere text-foreground/90">{{ proto.privileged_request!.reason }}</blockquote>
          <template #meta>
            <Badge variant="secondary" class="font-normal">{{ t(`activity.origins.${proto.privileged_request!.origin}`) }}</Badge>
            <time :datetime="proto.privileged_request!.at" :title="formatMoment(proto.privileged_request!.at)">
              {{ formatRelative(Date.parse(proto.privileged_request!.at), now) }}
            </time>
          </template>
          <template #action>
            <Button as-child size="sm">
              <RouterLink :to="{ name: 'proto', params: { name: proto.name } }" :aria-label="t('alerts.reviewOne', { name: proto.name })">
                {{ t("alerts.review") }}
                <ArrowRight />
              </RouterLink>
            </Button>
          </template>
        </AlertItem>
      </section>

      <section v-if="full.length > 0" class="grid gap-2" aria-labelledby="alerts-memory">
        <div class="grid gap-0.5">
          <h3 id="alerts-memory" class="text-sm font-medium">{{ t("alerts.groups.memory") }}</h3>
          <p class="text-sm text-muted-foreground">{{ t("alerts.memoryLimits") }}</p>
        </div>
        <AlertItem v-for="proto in full" :key="`memory-${proto.name}`" :icon="MemoryStick" :tone="memoryAlert(proto.memory) === 'killed' ? 'danger' : 'warning'">
          <template #title>
            <template v-if="memoryAlert(proto.memory) === 'killed'">
              {{ t("alerts.memoryKilled", { name: proto.name, count: proto.memory!.oom_kills }, proto.memory!.oom_kills) }}
            </template>
            <template v-else>{{ t("alerts.memoryNear", { name: proto.name, share: formatShare(proto.memory!.used ?? 0, proto.memory!.limit ?? 1) }) }}</template>
          </template>
          <template #action>
            <Button as-child variant="outline" size="sm">
              <RouterLink :to="{ name: 'proto', params: { name: proto.name } }" :aria-label="t('protoRow.open', { name: proto.name })">
                {{ t("alerts.openProto") }}
                <ArrowRight />
              </RouterLink>
            </Button>
          </template>
        </AlertItem>
      </section>

      <section v-if="lost.length > 0" class="grid gap-2" aria-labelledby="alerts-guests">
        <div class="grid gap-0.5">
          <h3 id="alerts-guests" class="text-sm font-medium">{{ t("alerts.groups.guests") }}</h3>
          <p class="text-sm text-muted-foreground">
            {{ t("alerts.lostAccess") }}
            <RouterLink :to="{ name: 'guests' }" class="text-primary underline-offset-4 hover:underline">{{ t("alerts.seeGuests") }}</RouterLink>
          </p>
        </div>
        <LostAccessAlert v-for="guest in lost" :key="guest.email" :guest="guest" :now="now" @extend="extend(guest)" />
      </section>
    </CardContent>
    <ExtendGuestDialog v-model:open="extending" :guest="chosen" />
  </Card>
</template>
