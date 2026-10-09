<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { RotateCw } from "@lucide/vue";
import type { Proto } from "../../../shared/protos";
import LiveDot from "@/components/LiveDot.vue";
import LogViewer from "@/components/LogViewer.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useActionsStore } from "@/stores/actions";

// The services of a Proto beside the logs of one of them: the one of the address
// (/protos/:name/services/:service/logs), else the first.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const route = useRoute();
const actions = useActionsStore();
const selected = computed(() => {
  const asked = typeof route.params.service === "string" ? route.params.service : undefined;
  return asked ?? props.proto.services[0]?.name;
});
const healthLabel = (health: string) => t(`proto.health.${health}`, health);
</script>

<template>
  <div class="grid grid-cols-1 gap-4 *:min-w-0 lg:grid-cols-[20rem_minmax(0,1fr)]">
    <Card class="gap-2 self-start card-elevated">
      <CardHeader>
        <CardTitle>{{ t("proto.servicesTitle") }}</CardTitle>
        <CardDescription>{{ t("proto.servicesDescription") }}</CardDescription>
      </CardHeader>
      <CardContent>
        <p v-if="proto.error" class="text-sm break-words text-destructive" role="alert">{{ proto.error }}</p>
        <p v-else-if="proto.services.length === 0" class="text-sm text-muted-foreground">{{ t("proto.noCompose") }}</p>
        <ul v-else class="grid gap-1">
          <li v-for="service in proto.services" :key="service.name" class="flex items-center gap-1">
            <RouterLink
              :to="{ name: 'logs', params: { name: proto.name, service: service.name } }"
              replace
              class="flex min-w-0 flex-1 items-center gap-2 rounded-md px-2 py-2 text-sm transition-colors"
              :class="selected === service.name ? 'bg-accent text-accent-foreground' : 'hover:bg-muted/60'"
              :aria-current="selected === service.name ? 'true' : undefined"
            >
              <LiveDot :state="service.state" />
              <span class="flex-1 truncate font-medium">{{ service.name }}</span>
              <StateBadge v-if="service.health" :state="service.health" :label="healthLabel(service.health)" />
              <span class="text-xs text-muted-foreground">{{ service.state }}</span>
            </RouterLink>
            <Button
              variant="ghost"
              size="icon-sm"
              :disabled="actions.running(proto.name)"
              :aria-label="t('proto.restartService', { service: service.name })"
              @click="actions.run(proto.name, 'restart', service.name)"
            >
              <RotateCw />
            </Button>
          </li>
        </ul>
      </CardContent>
    </Card>

    <Card class="h-[calc(100dvh-15rem)] min-h-96 gap-3 card-elevated">
      <CardHeader>
        <CardTitle>{{ selected ? t("logs.label", { service: selected }) : t("logs.pickService") }}</CardTitle>
      </CardHeader>
      <CardContent class="flex min-h-0 flex-1 flex-col">
        <!-- Another service, another stream: the viewer starts again. -->
        <LogViewer v-if="selected" :key="`${proto.name}/${selected}`" :proto="proto.name" :service="selected" />
        <p v-else class="text-sm text-muted-foreground">{{ t("proto.noCompose") }}</p>
      </CardContent>
    </Card>
  </div>
</template>
