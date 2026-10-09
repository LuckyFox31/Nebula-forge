<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import type { ActivityEntry } from "../../../shared/activity";
import LiveDot from "@/components/LiveDot.vue";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { actionLabel } from "@/lib/activity";
import { api, errorMessage } from "@/lib/api";
import { formatRelative } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";

// The last entries of Activity, read again after each action of the Observatory.
const { t } = useI18n();
const actions = useActionsStore();
const entries = ref<ActivityEntry[] | null>(null);
const error = ref("");
const now = ref(Date.now());

async function load() {
  try {
    entries.value = (await api<{ entries: ActivityEntry[] }>("/activity")).entries.slice(0, 5);
    error.value = "";
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  now.value = Date.now();
}

onMounted(load);
watch(
  () => Object.values(actions.states).filter((state) => state.status !== "running").length,
  () => void load(),
);
</script>

<template>
  <Card class="gap-2 card-elevated">
    <CardHeader class="flex items-center justify-between gap-2">
      <CardTitle class="flex items-center gap-2">
        <component :is="ICONS.activity" class="size-4 text-muted-foreground" aria-hidden="true" />
        {{ t("overview.recent") }}
      </CardTitle>
      <RouterLink :to="{ name: 'activity' }" class="text-sm text-primary hover:underline">{{ t("overview.seeAll") }}</RouterLink>
    </CardHeader>
    <CardContent>
      <p v-if="error" class="text-sm text-destructive" role="alert">{{ error }}</p>
      <div v-else-if="entries === null" class="grid gap-2">
        <Skeleton v-for="index in 4" :key="index" class="h-5 w-full" />
      </div>
      <p v-else-if="entries.length === 0" class="text-sm text-muted-foreground">{{ t("overview.noActivity") }}</p>
      <ul v-else class="grid grid-cols-1 gap-1.5">
        <li v-for="entry in entries" :key="entry.id" class="flex items-center gap-2 text-sm">
          <LiveDot :state="entry.result === 'failed' ? 'failed' : 'succeeded'" />
          <span class="min-w-0 flex-1 truncate" :title="entry.error ?? undefined">{{ actionLabel(entry) }}</span>
          <time class="shrink-0 text-xs text-muted-foreground tabular-nums" :datetime="new Date(entry.at).toISOString()">
            {{ formatRelative(entry.at, now) }}
          </time>
        </li>
      </ul>
    </CardContent>
  </Card>
</template>
