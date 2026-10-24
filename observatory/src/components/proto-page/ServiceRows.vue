<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import type { Proto } from "../../../shared/protos";
import { Badge } from "@/components/ui/badge";
import { serviceTone } from "@/lib/proto-tabs";

// The services of a Proto in rows (spec #195, mockup Proto, Overview): the dot of its state, its name (to its logs), its
// state, and its health chip when it has a healthcheck. Why its compose file cannot be read, or that it has none yet,
// instead of the rows.
defineProps<{ proto: Proto }>();
const { t } = useI18n();

/** The fill of the dot, by tone. */
const DOT = { ok: "bg-ok", warn: "bg-warn", bad: "bg-bad", faint: "bg-faint" } as const;
/** The chip of a health, by value. */
const HEALTH = { healthy: "ok", unhealthy: "destructive", starting: "warn" } as const;
</script>

<template>
  <p v-if="proto.error" class="m-0 text-sm break-words text-bad" role="alert">{{ proto.error }}</p>
  <p v-else-if="proto.services.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">{{ t("proto.noCompose") }}</p>
  <ul v-else class="m-0 list-none border-b border-line p-0">
    <li v-for="service in proto.services" :key="service.name" class="flex min-h-13 items-center gap-3.5 border-t border-line py-2">
      <span class="size-2 shrink-0 rounded-full" :class="DOT[serviceTone(service, proto.status)]" aria-hidden="true" />
      <RouterLink
        :to="{ name: 'logs', params: { name: proto.name, service: service.name } }"
        class="min-w-0 truncate font-display text-[15px] leading-none font-semibold text-ink no-underline hover:underline"
        :aria-label="t('proto.overview.logsOf', { service: service.name })"
      >
        {{ service.name }}
      </RouterLink>
      <span class="ml-auto shrink-0 text-[13px] text-mute">{{ t(`proto.serviceStates.${service.state}`, service.state) }}</span>
      <Badge v-if="service.health" :variant="HEALTH[service.health as keyof typeof HEALTH] ?? 'outline'">{{ t(`proto.health.${service.health}`, service.health) }}</Badge>
    </li>
  </ul>
</template>
