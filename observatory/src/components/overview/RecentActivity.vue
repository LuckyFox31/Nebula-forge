<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ChevronRight } from "@lucide/vue";
import type { ActivityEntry } from "../../../shared/activity";
import { SectionHeader } from "@/components/equinox";
import { Skeleton } from "@/components/ui/skeleton";
import { actionLabel } from "@/lib/activity";
import { api, errorMessage } from "@/lib/api";
import { formatClock, formatMoment, formatRelative } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";

// The last entries of Activity on the overview, read again after each action of the Observatory: on a
// computer the last four with their time, a failed one in bad; on a phone a single row, the last one,
// that leads to the page Activity.
withDefaults(defineProps<{ index?: number }>(), { index: 4 });
const { t } = useI18n();
const actions = useActionsStore();
const entries = ref<ActivityEntry[] | null>(null);
const error = ref("");
const now = ref(Date.now());

/** How many entries the overview shows. */
const SHOWN = 4;

async function load() {
  try {
    entries.value = (await api<{ entries: ActivityEntry[] }>(`/activity?limit=${SHOWN}`)).entries;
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
  <section aria-labelledby="overview-activity" class="flex flex-col gap-3 md:gap-4">
    <SectionHeader :index="index" id="overview-activity" :title="t('nav.activity')" class="max-md:sr-only">
      <template #action>
        <RouterLink :to="{ name: 'activity' }" class="text-sm">{{ t("overview.seeAll") }} →</RouterLink>
      </template>
    </SectionHeader>

    <p v-if="error" class="text-sm text-bad" role="alert">{{ error }}</p>
    <div v-else-if="entries === null" class="grid gap-2">
      <Skeleton v-for="row in 3" :key="row" class="h-8 w-full" />
    </div>
    <template v-else>
      <p v-if="entries.length === 0" class="m-0 hidden border-y border-line py-4 text-[15px] text-mute md:block">{{ t("overview.noActivity") }}</p>
      <ol v-else class="m-0 hidden list-none border-b border-line p-0 md:block">
        <li v-for="entry in entries" :key="entry.id" class="grid grid-cols-[56px_minmax(0,1fr)] items-baseline gap-4 border-t border-line py-3.5">
          <time class="font-mono text-xs font-medium text-faint tabular-nums" :datetime="new Date(entry.at).toISOString()" :title="formatMoment(entry.at)">
            {{ formatClock(entry.at) }}
          </time>
          <span class="min-w-0 text-[15px] leading-snug" :class="entry.result === 'failed' ? 'text-bad' : ''" :title="entry.error ?? undefined">
            {{ actionLabel(entry) }}
          </span>
        </li>
      </ol>

      <!-- A phone: one row, the last entry, to the page Activity. -->
      <RouterLink
        :to="{ name: 'activity' }"
        class="flex min-h-14 items-center gap-3 rounded-2xl px-4 text-sm text-ink no-underline shadow-[inset_0_0_0_1px_var(--line)] md:hidden"
      >
        <component :is="ICONS.activity" class="size-4 shrink-0 text-mute" aria-hidden="true" />
        <span class="min-w-0 flex-1 truncate">
          <template v-if="entries[0]">{{ t("overview.activityLast", { what: actionLabel(entries[0]), when: formatRelative(entries[0].at, now) }) }}</template>
          <template v-else>{{ t("nav.activity") }}</template>
        </span>
        <ChevronRight class="size-4 text-faint" aria-hidden="true" />
      </RouterLink>
    </template>
  </section>
</template>
