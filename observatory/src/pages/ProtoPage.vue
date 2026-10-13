<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, RouterView, useRoute } from "vue-router";
import { Code, ExternalLink, GitBranch, LoaderCircle, Play, RotateCw, Square, Trash2 } from "@lucide/vue";
import FadeScroll from "@/components/FadeScroll.vue";
import DeleteProtoDialog from "@/components/protos/DeleteProtoDialog.vue";
import PrivilegedBadge from "@/components/privileged/PrivilegedBadge.vue";
import ProtoStatus from "@/components/ProtoStatus.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ICONS } from "@/lib/icons";
import { useCurrentProto } from "@/lib/proto";
import { useActionsStore } from "@/stores/actions";
import { useMetricsStore } from "@/stores/metrics";
import { useProtosStore } from "@/stores/protos";

// A Proto: a header that stays in view, with its status, its links and its actions, then its tabs,
// each with its own address.
const { t } = useI18n();
const route = useRoute();
const protos = useProtosStore();
const metrics = useMetricsStore();
const actions = useActionsStore();
const { name, proto } = useCurrentProto();
const deleting = ref(false);
const busy = computed(() => actions.running(name.value));
const startable = computed(() => proto.value !== undefined && !proto.value.error && proto.value.services.length > 0);

const tabs = computed(() => [
  { route: "proto", label: t("proto.tabs.overview"), icon: ICONS.overview, active: ["proto"] },
  { route: "proto-services", label: t("proto.tabs.services"), icon: ICONS.logs, active: ["proto-services", "logs"] },
  { route: "proto-previews", label: t("proto.tabs.previews"), icon: ICONS.preview, active: ["proto-previews"] },
  { route: "proto-pulsars", label: t("proto.tabs.pulsars"), icon: ICONS.pulsar, active: ["proto-pulsars", "pulsar"] },
  { route: "proto-volumes", label: t("proto.tabs.volumes"), icon: ICONS.volume, active: ["proto-volumes"] },
  { route: "proto-sharing", label: t("proto.tabs.sharing"), icon: ICONS.sharing, active: ["proto-sharing"] },
  { route: "proto-variables", label: t("proto.tabs.variables"), icon: ICONS.variables, active: ["proto-variables"] },
  { route: "proto-configurations", label: t("proto.tabs.configurations"), icon: ICONS.configurations, active: ["proto-configurations-skills"] },
]);
// The tab of the route: the logs of a service and a Pulsar are in theirs.
const tabKey = computed(() => tabs.value.find((tab) => tab.active.includes(String(route.name)))?.route);
const hostOf = (url: string) => new URL(url).host;

/**
 * Starts the code-server of the Proto, then opens it (ADR 0031). The tab is opened at once, while the tap still counts
 * as one, else the browser would block it; it goes to code-server once it answers, or closes if it could not start.
 */
async function openCodeServer(proto: string, url: string) {
  const tab = window.open("", "_blank");
  if (tab) tab.opener = null;
  if (await actions.run(proto, "code-server-start")) {
    if (tab) tab.location.href = url;
    else window.location.assign(url);
  } else {
    tab?.close();
  }
}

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
  <div class="flex w-full flex-col gap-4">
    <p v-if="protos.error" class="mx-auto w-full max-w-[1600px] text-sm text-destructive" role="alert">{{ protos.error }}</p>
    <div v-if="protos.protos === null" class="mx-auto grid w-full max-w-[1600px] gap-3">
      <Skeleton class="h-9 w-64" />
      <Skeleton class="h-10 w-full" />
      <Skeleton class="h-72 w-full" />
    </div>
    <Card v-else-if="!proto" class="mx-auto w-full max-w-[1600px] border-dashed shadow-none">
      <CardHeader>
        <CardTitle>{{ t("protos.notFound", { name }) }}</CardTitle>
        <CardDescription>{{ t("protos.notFoundHint") }}</CardDescription>
      </CardHeader>
    </Card>

    <template v-else>
      <!-- Over the whole width, beyond the content: nothing of the page shows beside it as it scrolls. -->
      <div class="sticky top-14 z-20 -mx-4 -mt-4 border-b bg-background/85 px-4 pt-4 backdrop-blur sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8">
        <div class="mx-auto max-w-[1600px]">
        <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div class="flex min-w-0 items-center gap-3">
            <component :is="ICONS.proto" class="size-5 shrink-0 text-primary" aria-hidden="true" />
            <h1 class="truncate text-2xl font-semibold tracking-tight">{{ proto.name }}</h1>
            <ProtoStatus :status="proto.status" />
            <PrivilegedBadge :proto="proto" />
            <StateBadge :state="proto.session" :label="`${t('session.label')} · ${t(`session.${proto.session}`, proto.session)}`" class="hidden sm:inline-flex" />
          </div>
          <div class="ml-auto flex flex-wrap items-center gap-1.5">
            <LoaderCircle v-if="busy" class="size-4 animate-spin text-muted-foreground" aria-hidden="true" />
            <template v-if="startable">
              <Button variant="outline" size="sm" :disabled="busy || proto.status === 'running'" @click="actions.run(proto.name, 'start')">
                <Play />
                <span class="sr-only sm:not-sr-only">{{ t("activity.verbs.start") }}</span>
              </Button>
              <Button variant="outline" size="sm" :disabled="busy || proto.status === 'stopped'" @click="actions.run(proto.name, 'stop')">
                <Square />
                <span class="sr-only sm:not-sr-only">{{ t("activity.verbs.stop") }}</span>
              </Button>
              <Button variant="outline" size="sm" :disabled="busy" @click="actions.run(proto.name, 'restart')">
                <RotateCw />
                <span class="sr-only sm:not-sr-only">{{ t("activity.verbs.restart") }}</span>
              </Button>
            </template>
            <Button variant="ghost" size="icon-sm" class="text-destructive hover:text-destructive" :disabled="busy" :aria-label="t('proto.deleteProto', { name: proto.name })" @click="deleting = true">
              <Trash2 />
            </Button>
          </div>
        </div>
        <div class="mt-2">
          <div class="flex flex-wrap items-center gap-1">
            <Button
              v-for="preview in proto.previews"
              :key="preview.url"
              as="a"
              :href="preview.url"
              target="_blank"
              rel="noopener noreferrer"
              variant="secondary"
              size="sm"
            >
              <ExternalLink />
              {{ hostOf(preview.url) }}
            </Button>
            <template v-if="proto.code_server === 'running'">
              <Button as="a" :href="proto.codeServerUrl" target="_blank" rel="noopener noreferrer" variant="ghost" size="sm" :title="t('protoRow.codeHint')">
                <Code />
                {{ t("protoRow.code") }}
              </Button>
              <Button variant="ghost" size="icon-sm" :disabled="busy" :aria-label="t('protoRow.codeStop', { name: proto.name })" :title="t('protoRow.codeStop', { name: proto.name })" @click="actions.run(proto.name, 'code-server-stop')">
                <Square />
              </Button>
            </template>
            <Button v-else variant="ghost" size="sm" :disabled="busy" :title="t('protoRow.codeHint')" @click="openCodeServer(proto.name, proto.codeServerUrl)">
              <Code />
              {{ t("protoRow.code") }}
            </Button>
            <Button as-child variant="ghost" size="sm" :title="t('charts.hint')">
              <RouterLink :to="{ name: 'proto-charts', params: { name: proto.name } }">
                <component :is="ICONS.charts" />
                {{ t("charts.title") }}
              </RouterLink>
            </Button>
            <Button v-if="proto.github" as="a" :href="proto.github" target="_blank" rel="noopener noreferrer" variant="ghost" size="sm">
              <GitBranch />
              {{ t("protoRow.github") }}
            </Button>
          </div>
        </div>
        <nav class="-mb-px mt-2" :aria-label="t('proto.tabs.label')">
          <FadeScroll axis="x">
            <div class="flex gap-1">
              <RouterLink
                v-for="tab in tabs"
                :key="tab.route"
                :to="{ name: tab.route, params: { name: proto.name } }"
                class="flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap transition-colors"
                :class="tab.active.includes(String(route.name)) ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'"
                :aria-current="tab.active.includes(String(route.name)) ? 'page' : undefined"
              >
                <component :is="tab.icon" class="size-4" aria-hidden="true" />
                {{ tab.label }}
              </RouterLink>
            </div>
          </FadeScroll>
        </nav>
        </div>
      </div>

      <div class="mx-auto w-full max-w-[1600px]">
        <RouterView v-slot="{ Component }">
          <Transition name="page" mode="out-in">
            <component :is="Component" :key="tabKey" :proto="proto" />
          </Transition>
        </RouterView>
      </div>
      <DeleteProtoDialog v-model:open="deleting" :proto="proto" />
    </template>
  </div>
</template>
