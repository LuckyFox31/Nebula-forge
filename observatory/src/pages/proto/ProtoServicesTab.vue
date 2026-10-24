<script setup lang="ts">
import { computed } from "vue";
import { Translation, useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { RotateCw } from "@lucide/vue";
import type { Proto } from "../../../shared/protos";
import MonoLabel from "@/components/equinox/MonoLabel.vue";
import LogViewer from "@/components/LogViewer.vue";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import { Button } from "@/components/ui/button";
import { serviceTone } from "@/lib/proto-tabs";
import { useActionsStore } from "@/stores/actions";

// Services and logs of a Proto (spec #195, mockup Proto-services): the services of its compose file on the left, each
// with its state and a button that restarts it alone; on the right the logs of the one of the address
// (/protos/:name/services/:service/logs), else the first, live. On a phone, the list above the logs.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const route = useRoute();
const actions = useActionsStore();
const selected = computed(() => {
  const asked = typeof route.params.service === "string" ? route.params.service : undefined;
  return props.proto.services.find((service) => service.name === asked) ?? props.proto.services[0];
});

/** The fill of the dot, by tone. */
const DOT = { ok: "bg-ok", warn: "bg-warn", bad: "bg-bad", faint: "bg-faint" } as const;
</script>

<template>
  <TabColumns layout="split">
    <section class="flex min-w-0 flex-col gap-3.5" :aria-label="t('proto.servicesTitle')">
      <MonoLabel>{{ t("proto.services.fromCompose") }}</MonoLabel>
      <p v-if="proto.error" class="m-0 text-sm break-words text-bad" role="alert">{{ proto.error }}</p>
      <p v-else-if="proto.services.length === 0" class="m-0 text-sm text-mute">{{ t("proto.noCompose") }}</p>
      <ul v-else class="m-0 flex list-none flex-col gap-0.5 p-0">
        <li v-for="service in proto.services" :key="service.name" class="flex items-center gap-1">
          <RouterLink
            :to="{ name: 'logs', params: { name: proto.name, service: service.name } }"
            replace
            class="flex min-h-13 min-w-0 flex-1 items-center gap-2.5 rounded-lg px-3 text-sm font-medium text-ink no-underline transition-colors outline-none focus-visible:outline-2 focus-visible:outline-highlight"
            :class="selected?.name === service.name ? 'bg-nav-on' : 'hover:bg-raise-2'"
            :aria-current="selected?.name === service.name ? 'true' : undefined"
          >
            <span class="size-2 shrink-0 rounded-full" :class="DOT[serviceTone(service, proto.status)]" aria-hidden="true" />
            <span class="min-w-0 flex-1 truncate">{{ service.name }}</span>
            <span class="shrink-0 text-xs text-faint">{{ t(`proto.serviceStates.${service.state}`, service.state) }}</span>
          </RouterLink>
          <Button
            variant="ghost"
            size="icon"
            class="max-md:size-11"
            :disabled="actions.running(proto.name)"
            :aria-label="t('proto.restartService', { service: service.name })"
            :title="t('proto.restartService', { service: service.name })"
            @click="actions.run(proto.name, 'restart', service.name)"
          >
            <RotateCw aria-hidden="true" />
          </Button>
        </li>
      </ul>
      <Translation keypath="proto.services.warden" tag="p" scope="global" class="m-0 mt-2 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute">
        <template #command><span class="eq-mono">docker compose</span></template>
      </Translation>
    </section>

    <template #aside>
      <!-- Another service, another stream: the viewer starts again. -->
      <LogViewer v-if="selected" :key="`${proto.name}/${selected.name}`" :proto="proto.name" :service="selected.name" :health="selected.health" />
    </template>
  </TabColumns>
</template>
