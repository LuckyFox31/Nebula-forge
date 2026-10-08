<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ShieldAlert, ShieldCheck } from "@lucide/vue";
import type { PrivilegeVerb, Proto } from "../../../shared/protos";
import PrivilegeDialog from "@/components/privileged/PrivilegeDialog.vue";
import PrivilegedBadge from "@/components/privileged/PrivilegedBadge.vue";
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
      <div v-if="request" class="grid gap-1 rounded-md border bg-muted/40 p-3 text-sm">
        <p class="font-medium">{{ t("privileged.requestTitle") }}</p>
        <p class="break-words">{{ request.reason }}</p>
        <p class="text-xs text-muted-foreground">
          {{ t(`activity.origins.${request.origin}`) }} ·
          <time :datetime="request.at" :title="formatMoment(request.at)">{{ formatRelative(Date.parse(request.at)) }}</time>
        </p>
      </div>
      <p v-else-if="proto.privileged" class="text-sm text-muted-foreground">{{ t("privileged.revokeHint") }}</p>
      <p v-else class="text-sm text-muted-foreground">{{ t("privileged.howToAsk", { name: proto.name }) }}</p>
      <div class="flex flex-wrap gap-2">
        <template v-if="request">
          <Button variant="destructive" size="sm" :disabled="busy" @click="decide('approve')">{{ t("privileged.approve") }}</Button>
          <Button variant="outline" size="sm" :disabled="busy" @click="decide('deny')">{{ t("privileged.deny") }}</Button>
        </template>
        <Button v-else-if="proto.privileged" variant="outline" size="sm" :disabled="busy" @click="decide('revoke')">{{ t("privileged.revoke") }}</Button>
        <Button v-else variant="outline" size="sm" :disabled="busy" @click="decide('grant')">{{ t("privileged.grant") }}</Button>
      </div>
    </CardContent>
    <PrivilegeDialog v-model:open="deciding" :proto="proto.name" :verb="verb" />
  </Card>
</template>
