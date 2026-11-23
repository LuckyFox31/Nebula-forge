<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import type { Proto } from "../../../shared/protos";
import GithubAccessCard from "@/components/proto-page/GithubAccessCard.vue";
import PrivilegedCard from "@/components/privileged/PrivilegedCard.vue";
import ProtoActivity from "@/components/proto-page/ProtoActivity.vue";
import ProtoResources from "@/components/proto-page/ProtoResources.vue";
import ServiceRows from "@/components/proto-page/ServiceRows.vue";
import SideCard from "@/components/proto-page/SideCard.vue";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import DeleteProtoDialog from "@/components/protos/DeleteProtoDialog.vue";
import MemoryCard from "@/components/protos/MemoryCard.vue";
import SessionControl from "@/components/SessionControl.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatClock } from "@/lib/format";

// The Overview of a Proto (spec #195, mockup Proto): on the left what it uses over 24 hours with its peak, its services
// and its last entries of Activity; on the right its Claude session, its memory and its ceiling, its isolation; under
// both, deleting it. On a phone, one column, in that order.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const deleting = ref(false);

/** The chip of the session: LIVE while active, its state otherwise. */
const sessionChip = computed(() =>
  props.proto.session === "active"
    ? { label: t("proto.overview.live"), variant: "ok" as const }
    : { label: t(`session.${props.proto.session}`, props.proto.session), variant: props.proto.session === "failed" ? ("destructive" as const) : ("outline" as const) },
);
const sessionText = computed(() => {
  const started = props.proto.session === "active" && props.proto.session_started ? Date.parse(props.proto.session_started) : NaN;
  return Number.isNaN(started)
    ? t("proto.sessionDescription", { name: props.proto.name })
    : t("proto.sessionSince", { name: props.proto.name, time: formatClock(started) });
});
</script>

<template>
  <TabColumns>
    <ProtoResources :proto="proto" />
    <TabSection id="proto-services" :title="t('proto.servicesTitle')">
      <template #action>
        <Button as-child variant="outline" size="sm" class="max-md:h-11">
          <RouterLink :to="{ name: 'proto-services', params: { name: proto.name } }">{{ t("proto.seeLogs") }} →</RouterLink>
        </Button>
      </template>
      <ServiceRows :proto="proto" />
    </TabSection>
    <ProtoActivity :name="proto.name" />

    <template #aside>
      <GithubAccessCard :proto="proto" />
      <SideCard id="proto-session" :title="t('proto.sessionTitle')">
        <template #aside><Badge :variant="sessionChip.variant">{{ sessionChip.label }}</Badge></template>
        <p class="m-0 text-[13px] leading-normal text-mute">{{ sessionText }}</p>
        <SessionControl :name="proto.name" :session="proto.session" :restart-needed="proto.restartNeeded" :badge="false" full />
      </SideCard>
      <MemoryCard :proto="proto" />
      <PrivilegedCard :proto="proto" />
    </template>

    <template #after>
      <section class="flex flex-wrap items-center gap-4 rounded-2xl bg-bad-soft px-5 py-4.5 shadow-[inset_0_0_0_1px_var(--bad)]" aria-labelledby="proto-delete">
        <div class="flex min-w-0 flex-[1_1_320px] flex-col gap-1">
          <h2 id="proto-delete" class="m-0 font-display text-base leading-tight font-semibold text-bad">{{ t("proto.deleteProto", { name: proto.name }) }}</h2>
          <p class="m-0 text-[13px] text-mute">
            {{ t("proto.dangerDescription") }} {{ proto.github ? t("proto.deleteGithub") : t("proto.deleteNoGithub") }}
          </p>
        </div>
        <Button variant="destructive" class="max-md:h-11 max-md:w-full" @click="deleting = true">{{ t("proto.deleteButton", { name: proto.name }) }}</Button>
      </section>
      <DeleteProtoDialog v-model:open="deleting" :proto="proto" />
    </template>
  </TabColumns>
</template>
