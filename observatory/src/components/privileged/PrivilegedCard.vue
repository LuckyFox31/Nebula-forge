<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ShieldAlert, ShieldCheck, ShieldQuestion, TriangleAlert, X } from "@lucide/vue";
import type { PrivilegeVerb, Proto } from "../../../shared/protos";
import PrivilegeDialog from "@/components/privileged/PrivilegeDialog.vue";
import PrivilegedBadge from "@/components/privileged/PrivilegedBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatMoment, formatRelative } from "@/lib/format";
import { useActionsStore } from "@/stores/actions";

// Whether a Proto is a Privileged Proto (ADR 0030), the request waiting for the owner, and what the owner decides of
// it: approve or refuse the request, make the Proto privileged without one, revoke it; each after typing the password.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const actions = useActionsStore();
const deciding = ref(false);
const verb = ref<PrivilegeVerb>("approve");
const busy = computed(() => actions.running(props.proto.name));
const request = computed(() => props.proto.privileged_request);

function decide(chosen: PrivilegeVerb) {
  verb.value = chosen;
  deciding.value = true;
}
</script>

<template>
  <Card class="gap-3 card-elevated" :class="proto.privileged ? 'border-warning/40' : request ? 'border-primary/40' : ''">
    <CardHeader class="grid gap-1">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <CardTitle class="flex items-center gap-2">
          <component :is="proto.privileged ? ShieldAlert : ShieldCheck" class="size-4 text-muted-foreground" aria-hidden="true" />
          {{ t("privileged.title") }}
        </CardTitle>
        <PrivilegedBadge :proto="proto" />
      </div>
      <CardDescription>{{ proto.privileged ? t("privileged.privilegedDescription") : t("privileged.isolatedDescription") }}</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-3">
      <div v-if="request" class="grid gap-3 rounded-lg border border-primary/30 bg-primary/5 p-3 sm:p-4" role="group" :aria-labelledby="`request-${proto.name}`">
        <div class="flex items-start gap-3">
          <span class="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary" aria-hidden="true">
            <ShieldQuestion class="size-4" />
          </span>
          <div class="grid min-w-0 flex-1 gap-1.5">
            <p :id="`request-${proto.name}`" class="text-sm font-medium">{{ t("privileged.requestTitle") }}</p>
            <blockquote class="border-l-2 pl-3 text-sm wrap-anywhere">{{ request.reason }}</blockquote>
            <p class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
              <Badge variant="secondary" class="font-normal">{{ t(`activity.origins.${request.origin}`) }}</Badge>
              <time :datetime="request.at" :title="formatMoment(request.at)">{{ formatRelative(Date.parse(request.at)) }}</time>
            </p>
          </div>
        </div>
        <p class="flex items-start gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm" role="note">
          <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
          <span class="min-w-0">{{ t("privileged.approveWarning", { name: proto.name }) }}</span>
        </p>
      </div>
      <p v-else-if="proto.privileged" class="text-sm text-muted-foreground">{{ t("privileged.revokeHint") }}</p>
      <p v-else class="text-sm text-muted-foreground">{{ t("privileged.howToAsk", { name: proto.name }) }}</p>
      <div class="flex flex-wrap gap-2">
        <template v-if="request">
          <Button variant="destructive" size="sm" :disabled="busy" :aria-label="t('privileged.approveOne', { name: proto.name })" @click="decide('approve')">
            <ShieldAlert />{{ t("privileged.approve") }}
          </Button>
          <Button variant="outline" size="sm" :disabled="busy" :aria-label="t('privileged.denyOne', { name: proto.name })" @click="decide('deny')">
            <X />{{ t("privileged.deny") }}
          </Button>
        </template>
        <Button v-else-if="proto.privileged" variant="outline" size="sm" :disabled="busy" @click="decide('revoke')">{{ t("privileged.revoke") }}</Button>
        <Button v-else variant="outline" size="sm" :disabled="busy" @click="decide('grant')">{{ t("privileged.grant") }}</Button>
      </div>
    </CardContent>
    <PrivilegeDialog v-model:open="deciding" :proto="proto.name" :verb="verb" />
  </Card>
</template>
