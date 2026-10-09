<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { motion } from "motion-v";
import { LoaderCircle, Play, Square } from "@lucide/vue";
import type { Proto } from "../../../shared/protos";
import LiveDot from "@/components/LiveDot.vue";
import PrivilegedBadge from "@/components/privileged/PrivilegedBadge.vue";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatBytes, formatPercent } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";
import { useMetricsStore } from "@/stores/metrics";

// The Protos in a compact list: status, services, what they use, their Claude session, and a button
// to start or stop them without leaving the overview.
defineProps<{ protos: Proto[] }>();
const { t } = useI18n();
const actions = useActionsStore();
const metrics = useMetricsStore();

function services(proto: Proto) {
  if (proto.error) return t("protoRow.unreadable");
  const running = proto.services.filter((service) => service.state === "running").length;
  return t("protoRow.services", { running, n: proto.services.length }, proto.services.length);
}

function canToggle(proto: Proto) {
  return !proto.error && proto.services.length > 0;
}
</script>

<template>
  <ul class="divide-y">
    <motion.li
      v-for="(proto, index) in protos"
      :key="proto.name"
      class="flex items-center gap-3 px-1 py-2"
      :initial="{ opacity: 0, y: 6 }"
      :animate="{ opacity: 1, y: 0 }"
      :transition="{ delay: index * 0.035, duration: 0.25 }"
    >
      <LiveDot :state="proto.error ? 'unreadable' : proto.status" />
      <div class="grid min-w-0 flex-1">
        <RouterLink
          :to="{ name: 'proto', params: { name: proto.name } }"
          class="truncate font-medium hover:underline"
          :aria-label="t('protoRow.open', { name: proto.name })"
        >
          {{ proto.name }}
        </RouterLink>
        <span class="truncate text-xs text-muted-foreground">{{ services(proto) }}</span>
      </div>
      <PrivilegedBadge :proto="proto" />
      <span v-if="metrics.protoMetrics(proto.name)" class="hidden text-right text-xs tabular-nums text-muted-foreground sm:block">
        {{ formatPercent(metrics.protoMetrics(proto.name)!.cpu) }}<br />{{ formatBytes(metrics.protoMetrics(proto.name)!.memory) }}
      </span>
      <Tooltip>
        <TooltipTrigger as-child>
          <span class="flex items-center gap-1 text-xs text-muted-foreground">
            <component :is="ICONS.session" class="size-3.5" aria-hidden="true" />
            <LiveDot :state="proto.session" />
            <span class="sr-only">{{ t("session.label") }} {{ t(`session.${proto.session}`, proto.session) }}</span>
          </span>
        </TooltipTrigger>
        <TooltipContent>{{ t("session.label") }} · {{ t(`session.${proto.session}`, proto.session) }}</TooltipContent>
      </Tooltip>
      <Button
        v-if="canToggle(proto)"
        variant="ghost"
        size="icon-sm"
        :disabled="actions.running(proto.name)"
        :aria-label="`${proto.status === 'stopped' ? t('session.start') : t('session.stop')} ${proto.name}`"
        @click="actions.run(proto.name, proto.status === 'stopped' ? 'start' : 'stop')"
      >
        <LoaderCircle v-if="actions.running(proto.name)" class="animate-spin" />
        <Play v-else-if="proto.status === 'stopped'" />
        <Square v-else />
      </Button>
      <span v-else class="size-8" aria-hidden="true" />
    </motion.li>
  </ul>
</template>
