<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { motion } from "motion-v";
import { ArrowDown, ArrowUp, ChevronDown, RefreshCw } from "@lucide/vue";
import { ACTIVITY_ACTIONS, type ActivityAction, type ActivityEntry, NURSERY } from "../../shared/activity";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { actionLabel, actionVerb } from "@/lib/activity";
import { api, errorMessage } from "@/lib/api";
import { formatMoment, formatRelative } from "@/lib/format";
import { ICONS } from "@/lib/icons";

// Every action of the Observatory of the last 90 days, each refusal of the guard of the compose files
// the CLI wrote, each request of a Proto to its Docker the warden refused, and each command the Claude session of a
// Proto asked from its enclosure, newest first, each with where it was asked from, filtered in the browser by
// Proto, action and result; the message of a failure unfolds.
const { t } = useI18n();
const entries = ref<ActivityEntry[] | null>(null);
const loading = ref(false);
const error = ref("");
const proto = ref("");
const action = ref("");
const result = ref("");
const opened = ref(new Set<number>());
const NONE = ":none";
// Newest first, as the server gives them, or oldest first.
const oldestFirst = ref(false);

const protoOptions = computed(() => [...new Set((entries.value ?? []).map((entry) => entry.proto ?? NONE))].sort());
const actionOptions = computed(() => {
  const present = new Set((entries.value ?? []).map((entry) => entry.action));
  return ACTIVITY_ACTIONS.filter((candidate) => present.has(candidate));
});
const shown = computed(() =>
  (entries.value ?? []).filter(
    (entry) =>
      (!proto.value || (entry.proto ?? NONE) === proto.value) &&
      (!action.value || entry.action === action.value) &&
      (!result.value || entry.result === result.value),
  ).sort((a, b) => (oldestFirst.value ? a.at - b.at : b.at - a.at)),
);
const now = ref(Date.now());

/** An action in the filter: its verb and what it is on, without its Proto. */
function actionOption(name: ActivityAction): string {
  if (name.startsWith("session-")) return `${actionVerb(name)} · ${t("session.label")}`;
  if (name.startsWith("pulsar")) return `${actionVerb(name)} · ${name.startsWith("pulsars-") ? t("activity.subjects.allPulsars") : "Pulsar"}`;
  if (name.startsWith("volume")) return `${actionVerb(name)} · ${t("volumes.title")}`;
  if (name === "delete-with-volumes") return `${actionVerb(name)} · ${t("activity.subjects.withVolumes", { proto: "Proto" })}`;
  if (name === "docker-clean") return `${actionVerb(name)} · Docker`;
  if (name === "docker") return "Docker";
  if (name === "nebula") return "nebula";
  if (name === "expose" || name === "unexpose") return `${actionVerb(name)} · Preview`;
  if (name.startsWith("guest-")) return `${actionVerb(name)} · ${t("activity.guest")}`;
  if (name.startsWith("sharing-")) return `${actionVerb(name)} · MFA`;
  if (name === "guests-sync") return `${actionVerb(name)} · Cloudflare Access`;
  if (name.startsWith("skill-")) return `${actionVerb(name)} · Skill`;
  if (name.startsWith("config-marketplace-")) return `${actionVerb(name)} · Marketplace`;
  if (name.startsWith("config-plugin-")) return `${actionVerb(name)} · Plugin`;
  if (name.startsWith("privileged-")) return `${actionVerb(name)} · Privileged Proto`;
  return `${actionVerb(name)} · Proto`;
}

function toggle(id: number) {
  const next = new Set(opened.value);
  if (!next.delete(id)) next.add(id);
  opened.value = next;
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    entries.value = (await api<{ entries: ActivityEntry[] }>("/activity")).entries;
    now.value = Date.now();
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

const selectClass =
  "h-9 rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30";

onMounted(load);
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div class="grid gap-0.5">
        <h1 class="text-2xl font-semibold tracking-tight">{{ t("activity.title") }}</h1>
        <p class="text-sm text-muted-foreground">{{ t("activity.description") }}</p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <select v-model="proto" :class="selectClass" :aria-label="t('activity.filterProto')">
          <option value="">{{ t("activity.allProtos") }}</option>
          <option v-for="option in protoOptions" :key="option" :value="option">
            {{ option === NONE ? t("activity.noProto") : option === NURSERY ? "Nursery" : option }}
          </option>
        </select>
        <select v-model="action" :class="selectClass" :aria-label="t('activity.filterAction')">
          <option value="">{{ t("activity.allActions") }}</option>
          <option v-for="option in actionOptions" :key="option" :value="option">{{ actionOption(option) }}</option>
        </select>
        <select v-model="result" :class="selectClass" :aria-label="t('activity.filterResult')">
          <option value="">{{ t("activity.allResults") }}</option>
          <option value="succeeded">{{ t("activity.succeeded") }}</option>
          <option value="failed">{{ t("activity.failed") }}</option>
        </select>
        <Button variant="outline" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" />
          {{ t("common.refresh") }}
        </Button>
      </div>
    </div>
    <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>

    <Card v-if="entries === null && !error" class="gap-3 p-4 card-elevated">
      <Skeleton v-for="index in 8" :key="index" class="h-9 w-full" />
    </Card>
    <Card v-else-if="entries?.length === 0" class="items-center gap-3 py-12 text-center card-elevated">
      <component :is="ICONS.activity" class="size-10 text-muted-foreground" aria-hidden="true" />
      <p class="max-w-md text-sm text-muted-foreground">{{ t("activity.empty") }}</p>
    </Card>
    <Card v-else-if="entries" class="py-2 card-elevated">
      <CardContent class="px-0">
        <Table class="[&_td:first-child:not([colspan])]:pl-4 [&_td:last-child:not([colspan])]:pr-4 [&_th:first-child]:pl-4 [&_th:last-child]:pr-4">
          <TableHeader>
            <TableRow>
              <TableHead class="w-56" :aria-sort="oldestFirst ? 'ascending' : 'descending'">
                <button
                  type="button"
                  class="inline-flex items-center gap-1 rounded-sm hover:text-foreground"
                  :aria-label="oldestFirst ? t('activity.sortNewest') : t('activity.sortOldest')"
                  @click="oldestFirst = !oldestFirst"
                >
                  {{ t("activity.when") }}
                  <ArrowUp v-if="oldestFirst" class="size-3.5" aria-hidden="true" />
                  <ArrowDown v-else class="size-3.5" aria-hidden="true" />
                </button>
              </TableHead>
              <TableHead>{{ t("activity.action") }}</TableHead>
              <TableHead class="w-40">{{ t("activity.result") }}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow v-if="shown.length === 0">
              <TableCell colspan="3" class="py-8 text-center text-muted-foreground">{{ t("activity.noMatch") }}</TableCell>
            </TableRow>
            <template v-for="(entry, index) in shown" :key="entry.id">
              <motion.tr
                class="border-b transition-colors hover:bg-muted/50"
                :initial="{ opacity: 0, y: 4 }"
                :animate="{ opacity: 1, y: 0 }"
                :transition="{ delay: Math.min(index, 20) * 0.02, duration: 0.2 }"
              >
                <TableCell class="align-top tabular-nums">
                  <time :datetime="new Date(entry.at).toISOString()" :title="formatMoment(entry.at)">{{ formatMoment(entry.at) }}</time>
                  <span class="block text-xs text-muted-foreground">{{ formatRelative(entry.at, now) }}</span>
                </TableCell>
                <TableCell class="align-top font-medium whitespace-normal">
                  {{ actionLabel(entry) }}
                  <span v-if="entry.reason" class="block text-xs font-normal break-words text-muted-foreground">{{ t("privileged.reason", { reason: entry.reason }) }}</span>
                  <span class="block text-xs font-normal text-muted-foreground">{{ t(`activity.origins.${entry.origin}`) }}</span>
                </TableCell>
                <TableCell class="align-top">
                  <div class="flex items-center gap-2">
                    <StateBadge :state="entry.result" :label="entry.result === 'succeeded' ? t('activity.succeeded') : t('activity.failed')" />
                    <Button
                      v-if="entry.error"
                      variant="ghost"
                      size="icon-xs"
                      :aria-expanded="opened.has(entry.id)"
                      :aria-label="opened.has(entry.id) ? t('activity.hideError') : t('activity.showError')"
                      @click="toggle(entry.id)"
                    >
                      <ChevronDown class="transition-transform" :class="{ 'rotate-180': opened.has(entry.id) }" />
                    </Button>
                  </div>
                </TableCell>
              </motion.tr>
              <TableRow v-if="entry.error && opened.has(entry.id)" class="hover:bg-transparent">
                <TableCell colspan="3" class="p-0">
                  <pre class="bg-destructive/5 px-4 py-2.5 font-mono text-xs wrap-anywhere whitespace-pre-wrap text-destructive">{{ entry.error }}</pre>
                </TableCell>
              </TableRow>
            </template>
          </TableBody>
        </Table>
      </CardContent>
    </Card>
    <p v-if="entries?.length" class="text-right text-xs text-muted-foreground">{{ t("activity.count", { n: shown.length }, shown.length) }}</p>
  </div>
</template>
