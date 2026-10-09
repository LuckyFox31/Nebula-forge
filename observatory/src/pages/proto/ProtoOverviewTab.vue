<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ChevronRight, Trash2 } from "@lucide/vue";
import type { Proto } from "../../../shared/protos";
import MetricChart from "@/components/MetricChart.vue";
import KpiTile from "@/components/overview/KpiTile.vue";
import PrivilegedCard from "@/components/privileged/PrivilegedCard.vue";
import MemoryCard from "@/components/protos/MemoryCard.vue";
import DeleteProtoDialog from "@/components/protos/DeleteProtoDialog.vue";
import RangePicker from "@/components/RangePicker.vue";
import SessionControl from "@/components/SessionControl.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatBytes, formatPercent, formatTick, formatTime } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useMetricsStore } from "@/stores/metrics";

// The overview of a Proto: what it uses, beside its Claude session, its services and its Previews.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const metrics = useMetricsStore();
const deleting = ref(false);
const current = computed(() => metrics.protoMetrics(props.proto.name));
const points = computed(() => metrics.history?.protos[props.proto.name] ?? []);
const tick = (at: number) => formatTick(at, metrics.range);
const time = (at: number) => formatTime(at, metrics.range);
const healthLabel = (health: string) => t(`proto.health.${health}`, health);
</script>

<template>
  <div class="grid items-start gap-4 2xl:grid-cols-12">
    <div class="grid min-w-0 gap-4 2xl:col-span-8">
    <Card class="min-w-0 gap-3 card-elevated">
      <CardHeader class="flex flex-wrap items-start justify-between gap-2">
        <div class="grid gap-1">
          <CardTitle>{{ t("proto.resources") }}</CardTitle>
          <CardDescription>{{ t("proto.resourcesDescription") }}</CardDescription>
        </div>
        <RangePicker v-model="metrics.range" :label="t('history.range')" />
      </CardHeader>
      <CardContent class="grid gap-4">
        <div class="grid gap-3 sm:grid-cols-2">
          <KpiTile
            :label="t('kpi.cpu')"
            :icon="ICONS.cpu"
            :value="metrics.latest ? (current?.cpu ?? 0) : null"
            :format="formatPercent"
            :detail="current ? t('proto.ofServer') : t('proto.nothingRunning')"
          />
          <KpiTile
            :label="t('kpi.memory')"
            :icon="ICONS.memory"
            :value="metrics.latest ? (current?.memory ?? 0) : null"
            :format="formatBytes"
            :detail="current ? undefined : t('proto.nothingRunning')"
          />
        </div>
        <div class="min-w-0">
          <p v-if="metrics.historyError" class="text-sm text-destructive" role="alert">{{ metrics.historyError }}</p>
          <div v-else-if="!metrics.history" class="grid gap-4 sm:grid-cols-2">
            <Skeleton class="h-52" />
            <Skeleton class="h-52" />
          </div>
          <p v-else-if="points.length === 0" class="py-10 text-center text-sm text-muted-foreground">{{ t("proto.nothingInRange") }}</p>
          <div v-else class="grid gap-4 sm:grid-cols-2">
            <div class="grid min-w-0 grid-cols-1 gap-1">
              <h3 class="text-xs font-medium text-muted-foreground">{{ t("history.cpu") }}</h3>
              <MetricChart class="h-52" :points="points" :series="[{ key: 'cpu', label: t('history.cpu'), color: 'var(--chart-1)' }]" :format="formatPercent" :tick="tick" :time="time" />
            </div>
            <div class="grid min-w-0 grid-cols-1 gap-1">
              <h3 class="text-xs font-medium text-muted-foreground">{{ t("history.memory") }}</h3>
              <MetricChart class="h-52" :points="points" :series="[{ key: 'memory', label: t('history.memory'), color: 'var(--chart-2)' }]" :format="formatBytes" :tick="tick" :time="time" />
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
    <Card class="gap-2 card-elevated">
      <CardHeader class="flex items-center justify-between">
        <CardTitle>{{ t("proto.servicesTitle") }}</CardTitle>
        <RouterLink :to="{ name: 'proto-services', params: { name: proto.name } }" class="text-sm text-primary hover:underline">{{ t("proto.seeLogs") }}</RouterLink>
      </CardHeader>
      <CardContent>
        <p v-if="proto.error" class="text-sm text-destructive" role="alert">{{ proto.error }}</p>
        <p v-else-if="proto.services.length === 0" class="text-sm text-muted-foreground">{{ t("proto.noCompose") }}</p>
        <ul v-else class="divide-y">
          <li v-for="service in proto.services" :key="service.name">
            <RouterLink
              :to="{ name: 'logs', params: { name: proto.name, service: service.name } }"
              class="-mx-2 flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-muted/60"
            >
              <span class="flex-1 truncate font-medium">{{ service.name }}</span>
              <StateBadge v-if="service.health" :state="service.health" :label="healthLabel(service.health)" />
              <StateBadge :state="service.state" />
              <ChevronRight class="size-4 text-muted-foreground" aria-hidden="true" />
            </RouterLink>
          </li>
        </ul>
      </CardContent>
    </Card>

    </div>

    <div class="grid content-start gap-4 md:grid-cols-2 2xl:col-span-4 2xl:grid-cols-1">
      <Card class="gap-3 card-elevated">
        <CardHeader class="grid gap-1">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <CardTitle class="flex items-center gap-2">
              <component :is="ICONS.session" class="size-4 text-muted-foreground" aria-hidden="true" />
              {{ t("proto.sessionTitle") }}
            </CardTitle>
            <StateBadge :state="proto.session" :label="`${t('session.label')} · ${t(`session.${proto.session}`, proto.session)}`" />
          </div>
          <CardDescription>{{ t("proto.sessionDescription", { name: proto.name }) }}</CardDescription>
        </CardHeader>
        <CardContent><SessionControl :name="proto.name" :session="proto.session" :restart-needed="proto.restartNeeded" :badge="false" full /></CardContent>
      </Card>

      <MemoryCard :proto="proto" />

      <PrivilegedCard :proto="proto" />

      <Card class="gap-2 card-elevated">
        <CardHeader class="flex items-center justify-between">
          <CardTitle>{{ t("proto.previewsTitle") }}</CardTitle>
          <RouterLink :to="{ name: 'proto-previews', params: { name: proto.name } }" class="text-sm text-primary hover:underline">{{ t("previews.exposeTitle") }}</RouterLink>
        </CardHeader>
        <CardContent>
          <p v-if="proto.previews.length === 0" class="text-sm text-muted-foreground">{{ t("previews.none") }}</p>
          <ul v-else class="grid gap-1.5">
            <li v-for="preview in proto.previews" :key="preview.url" class="flex items-center gap-2 text-sm">
              <component :is="ICONS.preview" class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
              <a :href="preview.url" target="_blank" rel="noopener noreferrer" class="truncate text-primary hover:underline">{{ preview.url }}</a>
              <span class="ml-auto shrink-0 text-xs text-muted-foreground">{{ preview.service ?? t("previews.routeByHand") }}</span>
            </li>
          </ul>
        </CardContent>
      </Card>
    </div>

    <Card class="flex-row flex-wrap items-center justify-between gap-3 border-destructive/30 px-6 py-4 2xl:col-span-12">
      <div class="grid gap-0.5">
        <p class="font-medium text-destructive">{{ t("proto.dangerTitle") }}</p>
        <p class="text-sm text-muted-foreground">{{ t("proto.dangerDescription") }}</p>
      </div>
      <Button variant="destructive" size="sm" @click="deleting = true">
        <Trash2 />
        {{ t("proto.deleteProto", { name: proto.name }) }}
      </Button>
    </Card>
    <DeleteProtoDialog v-model:open="deleting" :proto="proto" />
  </div>
</template>
