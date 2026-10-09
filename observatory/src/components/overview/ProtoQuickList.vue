<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { motion } from "motion-v";
import { ChevronRight } from "@lucide/vue";
import type { Proto } from "../../../shared/protos";
import ProtoStatus from "@/components/ProtoStatus.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";

// The Protos in a compact list: whether each one runs, its services, and a button to its page, where
// everything else is (starting it, its session, what it uses).
defineProps<{ protos: Proto[] }>();
const { t } = useI18n();

function services(proto: Proto) {
  if (proto.error) return t("protoRow.unreadable");
  const running = proto.services.filter((service) => service.state === "running").length;
  return t("protoRow.services", { running, n: proto.services.length }, proto.services.length);
}
</script>

<template>
  <ul class="divide-y">
    <motion.li
      v-for="(proto, index) in protos"
      :key="proto.name"
      class="flex min-w-0 items-center gap-3 py-2.5"
      :initial="{ opacity: 0, y: 6 }"
      :animate="{ opacity: 1, y: 0 }"
      :transition="{ delay: index * 0.035, duration: 0.25 }"
    >
      <div class="grid min-w-0 flex-1 gap-0.5">
        <span class="truncate font-medium" :title="proto.name">{{ proto.name }}</span>
        <span class="truncate text-xs text-muted-foreground">{{ services(proto) }}</span>
      </div>
      <StateBadge v-if="proto.error" state="unreadable" :label="t('status.unreadable')" />
      <ProtoStatus v-else :status="proto.status" />
      <Button as-child variant="outline" size="sm" class="shrink-0 max-sm:size-11">
        <RouterLink :to="{ name: 'proto', params: { name: proto.name } }" :aria-label="t('protoRow.open', { name: proto.name })">
          <span class="hidden sm:inline">{{ t("protoRow.openShort") }}</span>
          <ChevronRight />
        </RouterLink>
      </Button>
    </motion.li>
  </ul>
</template>
