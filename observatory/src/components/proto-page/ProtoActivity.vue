<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { Translation, useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import type { ActivityPage } from "../../../shared/activity";
import TabSection from "@/components/proto-page/TabSection.vue";
import { Skeleton } from "@/components/ui/skeleton";
import { actionSubject, actionVerb } from "@/lib/activity";
import { api, errorMessage } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import { currentLocale } from "@/i18n";
import { useActionsStore } from "@/stores/actions";
import { useSessionStore } from "@/stores/session";

// The last entries of Activity of a Proto (spec #195, mockup Proto, Overview): its time, the action with
// its verb in bold, a failure in bad, who asked on the right (hidden on a phone); "All of shop →" opens
// the page Activity filtered on it. Read again after each action of the Observatory, as the overview
// does: an action on the Proto shows here at once.
const props = defineProps<{ name: string }>();
const { t } = useI18n();
const actions = useActionsStore();
const session = useSessionStore();
const entries = ref<ActivityPage["entries"] | null>(null);
const error = ref("");

/** How many entries the tab shows. */
const SHOWN = 5;

const timeZone = computed(() => session.timezone ?? undefined);

async function load() {
  try {
    const params = new URLSearchParams({ proto: props.name, limit: String(SHOWN) });
    entries.value = (await api<ActivityPage>(`/activity?${params}`)).entries;
    error.value = "";
  } catch (caught) {
    error.value = errorMessage(caught);
  }
}

/** The time of an entry today, else its day and time: "21:40", "Thu 22, 09:12". */
function when(at: number): string {
  const sameDay = (moment: number) => new Date(moment).toLocaleDateString("en-CA", { timeZone: timeZone.value });
  const options: Intl.DateTimeFormatOptions =
    sameDay(at) === sameDay(Date.now()) ? { hour: "2-digit", minute: "2-digit" } : { weekday: "short", day: "numeric", hour: "2-digit", minute: "2-digit" };
  return new Date(at).toLocaleString(currentLocale(), { ...options, timeZone: timeZone.value });
}

onMounted(load);
watch(() => props.name, load);
watch(
  () => Object.values(actions.states).filter((state) => state.status !== "running").length,
  () => void load(),
);
</script>

<template>
  <TabSection id="proto-activity" :title="t('nav.activity')">
    <template #action>
      <RouterLink :to="{ name: 'activity', query: { proto: name } }" class="text-sm">{{ t("proto.overview.allOf", { name }) }} →</RouterLink>
    </template>
    <p v-if="error" class="m-0 text-sm text-bad" role="alert">{{ error }}</p>
    <div v-else-if="entries === null" class="grid gap-2"><Skeleton v-for="row in 3" :key="row" class="h-10 w-full" /></div>
    <p v-else-if="entries.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">{{ t("proto.overview.noActivity", { name }) }}</p>
    <ol v-else class="m-0 list-none border-b border-line p-0">
      <li v-for="entry in entries" :key="entry.id" class="flex min-h-13 items-center gap-3.5 border-t border-line py-2.5">
        <time class="w-14 shrink-0 eq-mono text-faint tabular-nums" :class="when(entry.at).length > 5 ? 'w-auto' : ''" :datetime="new Date(entry.at).toISOString()" :title="formatMoment(entry.at)">
          {{ when(entry.at) }}
        </time>
        <Translation
          keypath="activity.label"
          tag="span"
          scope="global"
          class="min-w-0 flex-1 text-sm leading-snug break-words"
          :class="entry.result === 'failed' ? 'text-bad' : ''"
          :title="entry.error ?? undefined"
        >
          <template #verb><b class="font-semibold">{{ actionVerb(entry.action) }}</b></template>
          <template #subject>{{ actionSubject(entry) }}</template>
        </Translation>
        <span class="eq-label shrink-0 max-md:hidden">{{ t(`activityPage.origins.${entry.origin}`) }}</span>
      </li>
    </ol>
  </TabSection>
</template>
