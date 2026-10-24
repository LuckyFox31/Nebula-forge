<script setup lang="ts">
import { computed, onMounted, onUnmounted } from "vue";
import { useI18n } from "vue-i18n";
import { Sparkles } from "@lucide/vue";
import FadeScroll from "@/components/FadeScroll.vue";
import NebulaMark from "@/components/brand/NebulaMark.vue";
import AlertsCard from "@/components/overview/AlertsCard.vue";
import KpiTile from "@/components/overview/KpiTile.vue";
import NewProtoDialog from "@/components/overview/NewProtoDialog.vue";
import NurseryCard from "@/components/overview/NurseryCard.vue";
import ProtoQuickList from "@/components/overview/ProtoQuickList.vue";
import RecentActivity from "@/components/overview/RecentActivity.vue";
import ServerHistory from "@/components/overview/ServerHistory.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatBytes, formatClock, formatNumber, formatPercent } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { usePulsarsSummary } from "@/lib/pulsars-summary";
import { useMetricsStore } from "@/stores/metrics";
import { useProtosStore } from "@/stores/protos";

// The state of Nebula on one screen of a computer: the key figures, the alerts if any, the charts of
// the server, the Protos, the Nursery and the last actions.
const { t } = useI18n();
const protos = useProtosStore();
const metrics = useMetricsStore();
const pulsars = usePulsarsSummary();

const server = computed(() => metrics.latest?.server ?? null);
const list = computed(() => protos.protos ?? []);
const running = computed(() => (protos.protos ? list.value.filter((proto) => proto.status !== "stopped").length : null));
const sessions = computed(() => {
  if (!protos.protos || !protos.nursery) return null;
  return list.value.filter((proto) => proto.session === "active").length + (protos.nursery.session === "active" ? 1 : 0);
});
const share = (used: number, total: number) => (total > 0 ? used / total : 0);
const shareTone = (value: number) => (value >= 0.95 ? "danger" : value >= 0.85 ? "warning" : "default");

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
        <h1 class="text-2xl font-semibold tracking-tight">{{ t("overview.title") }}</h1>
        <p class="text-sm text-muted-foreground">
          {{ t("overview.subtitle") }}
          <span v-if="metrics.latest" class="tabular-nums">· {{ t("overview.sampledAt", { time: formatClock(metrics.latest.at) }) }}</span>
        </p>
      </div>
      <NewProtoDialog />
    </div>

    <p v-if="!metrics.latest && metrics.connected" class="text-sm text-muted-foreground" role="status">{{ t("overview.collecting") }}</p>
    <div class="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      <KpiTile
        :label="t('kpi.cpu')"
        :icon="ICONS.cpu"
        :value="server?.cpu ?? null"
        :format="formatPercent"
        :share="server?.cpu"
        :tone="server ? shareTone(server.cpu) : 'default'"
        :detail="t('kpi.cpuDetail')"
      />
      <KpiTile
        :label="t('kpi.memory')"
        :icon="ICONS.memory"
        :value="server ? share(server.memoryUsed, server.memoryTotal) : null"
        :format="formatPercent"
        :share="server ? share(server.memoryUsed, server.memoryTotal) : undefined"
        :detail="server ? t('kpi.ofTotal', { used: formatBytes(server.memoryUsed), total: formatBytes(server.memoryTotal) }) : undefined"
      />
      <KpiTile
        :label="t('kpi.disk')"
        :icon="ICONS.disk"
        :value="server ? share(server.diskUsed, server.diskTotal) : null"
        :format="formatPercent"
        :share="server ? share(server.diskUsed, server.diskTotal) : undefined"
        :tone="server ? shareTone(share(server.diskUsed, server.diskTotal)) : 'default'"
        :detail="server ? t('kpi.ofTotal', { used: formatBytes(server.diskUsed), total: formatBytes(server.diskTotal) }) : undefined"
      />
      <KpiTile
        :label="t('kpi.protos')"
        :icon="ICONS.proto"
        :value="running"
        :format="(value) => `${formatNumber(Math.round(value))} / ${formatNumber(list.length)}`"
        :detail="protos.protos ? t('kpi.protosDetail', { n: list.length }, list.length) : undefined"
      />
      <KpiTile
        :label="t('kpi.sessions')"
        :icon="ICONS.session"
        :value="sessions"
        :format="(value) => formatNumber(Math.round(value))"
        :detail="t('kpi.sessionsDetail')"
      />
      <KpiTile
        :label="t('kpi.pulsars')"
        :icon="ICONS.pulsars"
        :value="pulsars.total.value"
        :format="(value) => formatNumber(Math.round(value))"
        :text="pulsars.paused.value === null ? undefined : pulsars.paused.value ? t('kpi.pulsarsPaused') : t('kpi.pulsarsActive')"
        :tone="pulsars.paused.value ? 'warning' : pulsars.paused.value === false ? 'success' : 'default'"
        :detail="pulsars.total.value === null ? undefined : t('kpi.pulsarsDetail', { n: pulsars.total.value }, pulsars.total.value)"
      />
    </div>
    <p v-if="metrics.latest?.error" class="text-sm text-destructive" role="alert">
      {{ t("overview.dockerError", { error: metrics.latest.error }) }}
    </p>
    <AlertsCard />

    <div class="grid grid-cols-1 gap-4 *:min-w-0 xl:grid-cols-12">
      <ServerHistory class="xl:col-span-7" />

      <Card class="gap-2 pb-0 card-elevated xl:col-span-5">
        <CardHeader class="flex items-center justify-between gap-2">
          <div class="grid gap-1">
            <CardTitle class="flex items-center gap-2">
              <component :is="ICONS.proto" class="size-4 text-muted-foreground" aria-hidden="true" />
              {{ t("overview.protosTitle") }}
            </CardTitle>
            <CardDescription v-if="protos.protos">
              {{ t("overview.protosRunning", { running: running ?? 0, total: list.length }) }}
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent class="px-0">
          <FadeScroll class="max-h-[16rem] px-6 pb-3">
          <p v-if="protos.error" class="text-sm text-destructive" role="alert">{{ protos.error }}</p>
          <div v-else-if="protos.protos === null" class="grid gap-3 py-1">
            <Skeleton v-for="index in 4" :key="index" class="h-9 w-full" />
          </div>
          <div v-else-if="list.length === 0" class="flex flex-col items-center gap-3 py-6 text-center">
            <NebulaMark class="size-14" />
            <div class="grid gap-1">
              <p class="font-medium">{{ t("empty.title") }}</p>
              <p class="max-w-sm text-sm text-muted-foreground">{{ t("empty.description") }}</p>
            </div>
            <NewProtoDialog variant="outline" />
            <p class="flex max-w-sm items-center gap-1.5 text-xs text-muted-foreground">
              <Sparkles class="size-3.5 shrink-0" aria-hidden="true" />
              {{ t("empty.nursery") }}
            </p>
          </div>
          <ProtoQuickList v-else :protos="list" />
          </FadeScroll>
        </CardContent>
      </Card>

      <NurseryCard class="xl:col-span-7" />
      <RecentActivity class="xl:col-span-5" />
    </div>
  </div>
</template>
