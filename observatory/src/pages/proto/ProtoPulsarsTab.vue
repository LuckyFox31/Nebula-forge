<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { Pause, Play, Plus, RefreshCw } from "@lucide/vue";
import { ALL_PULSARS } from "../../../shared/activity";
import type { Proto } from "../../../shared/protos";
import type { Pulsar, PulsarsState } from "../../../shared/pulsars";
import LiveDot from "@/components/LiveDot.vue";
import PulsarDetail from "@/components/pulsars/PulsarDetail.vue";
import PulsarForm from "@/components/pulsars/PulsarForm.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { formatRelative } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { scheduleInWords } from "@/lib/schedule-words";
import { useActionsStore } from "@/stores/actions";

// The Pulsars of a Proto beside the one of the address (/protos/:name/pulsars/:pulsar), else the
// first: each with its Planning in words, its next Pulse and the result of its last. A Pulsar is
// created or edited in a side panel; the global switch pauses or resumes those of every Proto.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const actions = useActionsStore();
const state = ref<PulsarsState | null>(null);
const loading = ref(false);
const error = ref("");
// The form open: a new Pulsar, or the edit of one.
const form = ref<{ pulsar?: Pulsar } | null>(null);
const detail = ref<InstanceType<typeof PulsarDetail> | null>(null);

const selected = computed(() => {
  const asked = typeof route.params.pulsar === "string" ? route.params.pulsar : undefined;
  const pulsars = state.value?.pulsars ?? [];
  return asked ? pulsars.find((pulsar) => pulsar.name === asked) : pulsars[0];
});
const asked = computed(() => (typeof route.params.pulsar === "string" ? route.params.pulsar : undefined));

async function load() {
  loading.value = true;
  try {
    state.value = await api<PulsarsState>(`/protos/${encodeURIComponent(props.proto.name)}/pulsars`);
    error.value = "";
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

async function toggleAll() {
  if (await actions.runOnAllPulsars(state.value?.paused ? "pulsars-resume-all" : "pulsars-pause-all")) await load();
}

async function saved(name: string) {
  form.value = null;
  await load();
  await router.replace({ name: "pulsar", params: { name: props.proto.name, pulsar: name } });
  await detail.value?.load();
}

async function deleted() {
  await load();
  await router.replace({ name: "proto-pulsars", params: { name: props.proto.name } });
}

onMounted(load);
watch(() => props.proto.name, load);
</script>

<template>
  <div class="grid gap-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <p class="text-sm text-muted-foreground">{{ t("pulsars.description") }}</p>
      <div class="flex flex-wrap items-center gap-2">
        <Button variant="ghost" size="sm" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" />
          {{ t("common.refresh") }}
        </Button>
        <Button v-if="state" variant="outline" size="sm" :disabled="actions.running(ALL_PULSARS)" @click="toggleAll">
          <component :is="state.paused ? Play : Pause" />
          {{ state.paused ? t("pulsars.resumeAll") : t("pulsars.pauseAll") }}
        </Button>
        <Button size="sm" @click="form = {}">
          <Plus />
          {{ t("pulsars.new") }}
        </Button>
      </div>
    </div>
    <p v-if="state?.paused" class="rounded-lg border border-warning/40 bg-warning/10 px-4 py-2.5 text-sm" role="status">{{ t("pulsars.allPaused") }}</p>
    <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>

    <div v-if="state === null && !error" class="grid grid-cols-1 gap-4 *:min-w-0 xl:grid-cols-[22rem_minmax(0,1fr)]">
      <Skeleton class="h-72" />
      <Skeleton class="h-72" />
    </div>
    <Card v-else-if="state?.pulsars.length === 0" class="items-center gap-3 py-12 text-center card-elevated">
      <component :is="ICONS.pulsar" class="size-10 text-muted-foreground" aria-hidden="true" />
      <p class="max-w-md text-sm text-muted-foreground">{{ t("pulsars.empty", { name: proto.name }) }}</p>
      <Button variant="outline" size="sm" @click="form = {}">
        <Plus />
        {{ t("pulsars.new") }}
      </Button>
    </Card>
    <div v-else-if="state" class="grid grid-cols-1 items-start gap-4 *:min-w-0 xl:grid-cols-[22rem_minmax(0,1fr)]">
      <Card class="gap-2 py-3 card-elevated">
        <CardHeader class="px-4">
          <CardTitle>{{ t("pulsars.title") }}</CardTitle>
        </CardHeader>
        <CardContent class="px-2">
          <ul class="grid gap-1">
            <li v-for="pulsar in state.pulsars" :key="pulsar.name">
              <RouterLink
                :to="{ name: 'pulsar', params: { name: proto.name, pulsar: pulsar.name } }"
                replace
                class="grid gap-0.5 rounded-md px-3 py-2 transition-colors"
                :class="selected?.name === pulsar.name ? 'bg-accent text-accent-foreground' : 'hover:bg-muted/60'"
                :aria-current="selected?.name === pulsar.name ? 'true' : undefined"
              >
                <span class="flex items-center gap-2">
                  <LiveDot :state="pulsar.lastPulse?.status ?? 'none'" />
                  <span class="flex-1 truncate font-medium">{{ pulsar.name }}</span>
                  <span v-if="!pulsar.enabled" class="text-xs text-warning">{{ t("pulsars.paused") }}</span>
                  <span class="text-xs text-muted-foreground">{{ t(`pulsars.kinds.${pulsar.kind}`) }}</span>
                </span>
                <span class="truncate pl-4 text-xs text-muted-foreground">{{ scheduleInWords(pulsar.schedule) ?? pulsar.schedule }}</span>
                <span v-if="pulsar.next" class="pl-4 text-xs text-muted-foreground">{{ t("pulsars.next", { time: formatRelative(Date.parse(pulsar.next)) }) }}</span>
              </RouterLink>
            </li>
          </ul>
        </CardContent>
      </Card>

      <PulsarDetail
        v-if="selected"
        ref="detail"
        :proto="proto.name"
        :pulsar="selected"
        :all-paused="state.paused"
        @changed="load"
        @edit="form = { pulsar: selected }"
        @deleted="deleted"
      />
      <Card v-else class="border-dashed shadow-none">
        <CardHeader>
          <CardTitle>{{ t("pulsars.gone", { name: asked ?? "", proto: proto.name }) }}</CardTitle>
          <CardDescription>{{ t("pulsars.pick") }}</CardDescription>
        </CardHeader>
      </Card>
    </div>

    <Sheet :open="form !== null" @update:open="(open) => !open && (form = null)">
      <SheetContent class="w-full gap-0 sm:max-w-2xl">
        <SheetHeader class="border-b">
          <SheetTitle>{{ form?.pulsar ? t("pulsarForm.editTitle", { name: form.pulsar.name }) : t("pulsarForm.newTitle", { proto: proto.name }) }}</SheetTitle>
          <SheetDescription>{{ t("pulsars.description") }}</SheetDescription>
        </SheetHeader>
        <div class="min-h-0 flex-1 overflow-y-auto">
          <PulsarForm v-if="form" :key="form.pulsar?.name ?? ':new'" :proto="proto.name" :pulsar="form.pulsar" @done="saved" @cancel="form = null" />
        </div>
      </SheetContent>
    </Sheet>
  </div>
</template>
