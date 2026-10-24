<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { motion } from "motion-v";
import { ExternalLink, Search } from "@lucide/vue";
import type { Proto } from "../../shared/protos";
import LiveDot from "@/components/LiveDot.vue";
import NebulaMark from "@/components/brand/NebulaMark.vue";
import NewProtoDialog from "@/components/overview/NewProtoDialog.vue";
import ProtoRowMenu from "@/components/protos/ProtoRowMenu.vue";
import PrivilegedBadge from "@/components/privileged/PrivilegedBadge.vue";
import ProtoStatus from "@/components/ProtoStatus.vue";
import RestartNeeded from "@/components/RestartNeeded.vue";
import Sparkline from "@/components/Sparkline.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatBytes, formatPercent } from "@/lib/format";
import { useMetricsStore } from "@/stores/metrics";
import { useProtosStore } from "@/stores/protos";

// Every Proto in a table, to compare and browse them: status, services, Previews, what they use over
// the range of the history, their Claude session, and the menu of their actions. Cards on a phone.
const { t } = useI18n();
const protos = useProtosStore();
const metrics = useMetricsStore();
const filter = ref("");
const list = computed(() => {
  const needle = filter.value.trim().toLowerCase();
  return (protos.protos ?? []).filter((proto) => !needle || proto.name.includes(needle));
});

function servicesOf(proto: Proto) {
  if (proto.error) return t("protoRow.unreadable");
  const running = proto.services.filter((service) => service.state === "running").length;
  return t("protoRow.services", { running, n: proto.services.length }, proto.services.length);
}
const history = (name: string) => metrics.history?.protos[name] ?? [];
const hostOf = (url: string) => new URL(url).host;
const sessionLabel = (session: string) => `${t("session.label")} · ${t(`session.${session}`, session)}`;

onMounted(() => {
  protos.listen();
  metrics.listen();
});
onUnmounted(() => {
  protos.stop();
  metrics.stop();
});
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div class="grid gap-0.5">
        <h1 class="text-2xl font-semibold tracking-tight">{{ t("protos.title") }}</h1>
        <p class="text-sm text-muted-foreground">{{ t("protos.description") }}</p>
      </div>
      <div class="flex w-full items-center gap-2 sm:w-auto">
        <div class="relative min-w-0 flex-1 sm:flex-none">
          <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input v-model="filter" type="search" :aria-label="t('protos.filter')" :placeholder="t('protos.filter')" class="w-full pl-8 sm:w-56" />
        </div>
        <NewProtoDialog size="default" />
      </div>
    </div>
    <p v-if="protos.error" class="text-sm text-destructive" role="alert">{{ protos.error }}</p>

    <Card v-if="protos.protos === null" class="gap-3 p-4 card-elevated">
      <Skeleton v-for="index in 5" :key="index" class="h-10 w-full" />
    </Card>
    <Card v-else-if="protos.protos.length === 0" class="items-center gap-3 py-12 text-center card-elevated">
      <NebulaMark class="size-16" />
      <p class="font-medium">{{ t("empty.title") }}</p>
      <p class="max-w-md text-sm text-muted-foreground">{{ t("empty.description") }} {{ t("empty.nursery") }}</p>
      <NewProtoDialog variant="outline" />
    </Card>

    <template v-else>
      <!-- A computer: the table. -->
      <Card class="hidden py-0 card-elevated md:flex">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead class="pl-4">{{ t("protos.name") }}</TableHead>
              <TableHead>{{ t("protos.status") }}</TableHead>
              <TableHead>{{ t("protos.services") }}</TableHead>
              <TableHead>{{ t("protos.previews") }}</TableHead>
              <TableHead>{{ t("protos.cpu") }}</TableHead>
              <TableHead>{{ t("protos.memory") }}</TableHead>
              <TableHead>{{ t("protos.session") }}</TableHead>
              <TableHead class="w-12"><span class="sr-only">{{ t("common.actions") }}</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <motion.tr
              v-for="(proto, index) in list"
              :key="proto.name"
              class="border-b transition-colors hover:bg-muted/50"
              :initial="{ opacity: 0, y: 4 }"
              :animate="{ opacity: 1, y: 0 }"
              :transition="{ delay: index * 0.03, duration: 0.2 }"
            >
              <TableCell class="pl-4">
                <RouterLink :to="{ name: 'proto', params: { name: proto.name } }" class="flex items-center gap-2.5 font-medium hover:underline">
                  <LiveDot :state="proto.error ? 'unreadable' : proto.status" />
                  {{ proto.name }}
                </RouterLink>
                <PrivilegedBadge :proto="proto" class="mt-1" />
              </TableCell>
              <TableCell><ProtoStatus :status="proto.status" /></TableCell>
              <TableCell class="text-muted-foreground">{{ servicesOf(proto) }}</TableCell>
              <TableCell>
                <div v-if="proto.previews.length" class="flex flex-wrap gap-x-3 gap-y-1">
                  <a
                    v-for="preview in proto.previews"
                    :key="preview.url"
                    :href="preview.url"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="flex items-center gap-1 text-sm text-primary hover:underline"
                  >
                    {{ hostOf(preview.url) }}
                    <ExternalLink class="size-3" aria-hidden="true" />
                  </a>
                </div>
                <span v-else class="text-muted-foreground">{{ t("protos.noPreview") }}</span>
              </TableCell>
              <TableCell>
                <div class="flex items-center gap-2 tabular-nums">
                  <Sparkline :values="history(proto.name).map((point) => point.cpu)" color="var(--chart-1)" />
                  <span class="w-12 text-right text-sm">{{ metrics.protoMetrics(proto.name) ? formatPercent(metrics.protoMetrics(proto.name)!.cpu) : "—" }}</span>
                </div>
              </TableCell>
              <TableCell>
                <div class="flex items-center gap-2 tabular-nums">
                  <Sparkline :values="history(proto.name).map((point) => point.memory)" color="var(--chart-2)" />
                  <span class="w-16 text-right text-sm">{{ metrics.protoMetrics(proto.name) ? formatBytes(metrics.protoMetrics(proto.name)!.memory) : "—" }}</span>
                </div>
              </TableCell>
              <TableCell>
                <span class="inline-flex items-center gap-1.5">
                  <StateBadge :state="proto.session" :label="sessionLabel(proto.session)" />
                  <RestartNeeded v-if="proto.restartNeeded" />
                </span>
              </TableCell>
              <TableCell class="pr-3 text-right"><ProtoRowMenu :proto="proto" /></TableCell>
            </motion.tr>
          </TableBody>
        </Table>
      </Card>

      <!-- A phone: compact cards. -->
      <ul class="grid gap-3 md:hidden">
        <li v-for="proto in list" :key="proto.name">
          <Card class="gap-2 px-4 py-3 card-elevated">
            <div class="flex items-center gap-2">
              <LiveDot :state="proto.error ? 'unreadable' : proto.status" />
              <RouterLink :to="{ name: 'proto', params: { name: proto.name } }" class="min-w-0 flex-1 truncate font-medium">{{ proto.name }}</RouterLink>
              <PrivilegedBadge :proto="proto" />
              <ProtoStatus :status="proto.status" />
              <ProtoRowMenu :proto="proto" />
            </div>
            <p class="text-sm text-muted-foreground">{{ servicesOf(proto) }}</p>
            <div class="flex flex-wrap items-center gap-2 text-xs text-muted-foreground tabular-nums">
              <StateBadge :state="proto.session" :label="sessionLabel(proto.session)" />
              <RestartNeeded v-if="proto.restartNeeded" />
              <span v-if="metrics.protoMetrics(proto.name)">
                {{ formatPercent(metrics.protoMetrics(proto.name)!.cpu) }} · {{ formatBytes(metrics.protoMetrics(proto.name)!.memory) }}
              </span>
              <span>{{ t("protos.previewCount", { n: proto.previews.length }, proto.previews.length) }}</span>
            </div>
          </Card>
        </li>
      </ul>
    </template>
  </div>
</template>
