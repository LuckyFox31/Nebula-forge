<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ShieldAlert, ShieldCheck, ShieldQuestion, TriangleAlert, X } from "@lucide/vue";
import type { PrivilegeVerb, Proto } from "../../../shared/protos";
import PrivilegeDialog from "@/components/privileged/PrivilegeDialog.vue";
import PrivilegeRequestItem from "@/components/privileged/PrivilegeRequestItem.vue";
import SideCard from "@/components/proto-page/SideCard.vue";
import { Button } from "@/components/ui/button";
import { useActionsStore } from "@/stores/actions";

// Whether a Proto is isolated or a Privileged Proto (ADR 0030), in a card of its Overview (spec #195, mockup Proto):
// the request waiting for the owner, and what the owner decides of it: approve or refuse the request, make the Proto
// privileged without one, revoke it; each after typing the password. The Inbox sends its "Review" here.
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
  <SideCard id="proto-isolation" :title="proto.privileged ? t('privileged.title') : t('proto.header.isolated')">
    <template #icon>
      <ShieldAlert v-if="proto.privileged" class="size-[18px] text-warn" aria-hidden="true" />
      <ShieldQuestion v-else-if="request" class="size-[18px] text-highlight" aria-hidden="true" />
      <ShieldCheck v-else class="size-[18px] text-ok" aria-hidden="true" />
    </template>
    <p class="m-0 text-[13px] leading-normal text-mute">
      {{ proto.privileged ? t("privileged.privilegedDescription") : t("privileged.isolatedDescription") }}
    </p>
    <PrivilegeRequestItem v-if="request" :request="request" :title="t('privileged.requestTitle')">
      <p class="m-0 flex items-start gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="note">
        <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warn" aria-hidden="true" />
        <span class="min-w-0">{{ t("privileged.approveWarning", { name: proto.name }) }}</span>
      </p>
    </PrivilegeRequestItem>
    <p v-else-if="proto.privileged" class="m-0 text-[13px] leading-normal text-mute">{{ t("privileged.revokeHint") }}</p>
    <p v-else class="m-0 text-xs leading-normal text-faint">{{ t("privileged.howToAsk", { name: proto.name }) }}</p>
    <div v-if="request" class="grid grid-cols-2 gap-2">
      <Button variant="destructive" class="max-md:h-11" :disabled="busy" :aria-label="t('privileged.approveOne', { name: proto.name })" @click="decide('approve')">
        <ShieldAlert aria-hidden="true" />{{ t("privileged.approve") }}
      </Button>
      <Button variant="outline" class="max-md:h-11" :disabled="busy" :aria-label="t('privileged.denyOne', { name: proto.name })" @click="decide('deny')">
        <X aria-hidden="true" />{{ t("privileged.deny") }}
      </Button>
    </div>
    <Button v-else-if="proto.privileged" variant="outline" class="max-md:h-11" :disabled="busy" @click="decide('revoke')">{{ t("privileged.revoke") }}</Button>
    <Button v-else variant="outline" class="max-md:h-11" :disabled="busy" @click="decide('grant')">{{ t("privileged.grant") }}</Button>
    <PrivilegeDialog v-model:open="deciding" :proto="proto.name" :verb="verb" />
  </SideCard>
</template>
