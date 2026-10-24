<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { ArrowDown, ArrowUp } from "@lucide/vue";
import {
  ACTIVITY_PAGE_SIZE,
  type ActivityAction,
  type ActivityDays,
  type ActivityEntry,
  type ActivityFacets,
  type ActivityOrder,
  type ActivityOrigin,
  type ActivityPage,
  NO_PROTO,
  NURSERY,
} from "../../shared/activity";
import ActivityCalendar from "@/components/activity/ActivityCalendar.vue";
import JournalEntry from "@/components/activity/JournalEntry.vue";
import { SectionHeader } from "@/components/equinox";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { dayBefore, groupByDay, noonOf, weekFigures } from "@/lib/activity-calendar";
import { actionVerb } from "@/lib/activity";
import { api, errorMessage } from "@/lib/api";
import { ICONS } from "@/lib/icons";
import { currentLocale } from "@/i18n";
import { useSessionStore } from "@/stores/session";

// The Activity page (spec #195, mockup Activity): the week in one sentence, the year day by day (ActivityCalendar), then
// the journal, 30 entries at a time from the server, filtered there by Proto (the Nursery and "No Proto" included),
// action, result and origin, newest or oldest first, grouped by day. Every action of the Observatory, of the Claude
// sessions, the Nursery and the Pulses is in it, and each request the warden or the guard refused; never a value of a
// variable or a token. The days are those of the server, as the calendar counts them.
const { t } = useI18n();
const session = useSessionStore();
const route = useRoute();

const days = ref<ActivityDays | null>(null);
const entries = ref<ActivityEntry[] | null>(null);
const next = ref<string | null>(null);
const counts = ref<ActivityPage["counts"] | null>(null);
const facets = ref<ActivityFacets>({ protos: [], actions: [], origins: [] });
const loading = ref(false);
const error = ref("");

/**
 * The filters of the journal: "" for all. "problems" keeps the failures and the refusals, "succeeded" the others. The
 * Proto may come from the address, ?proto=shop: "All of shop →" on the Overview of a Proto opens the journal on it.
 */
const proto = ref(typeof route.query.proto === "string" ? route.query.proto : "");
const action = ref<ActivityAction | "">("");
const result = ref<"all" | "problems" | "succeeded">("all");
const origin = ref<ActivityOrigin | "all">("all");
const order = ref<ActivityOrder>("newest");

const timezone = computed(() => days.value?.timezone ?? session.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone);
const week = computed(() => (days.value ? weekFigures(days.value) : null));
const groups = computed(() => groupByDay(entries.value ?? [], timezone.value));
const filtered = computed(() => proto.value !== "" || action.value !== "" || result.value !== "all" || origin.value !== "all");

/** The query of a page of the journal, after the cursor of the page before when there is one. */
function query(after: string | null): string {
  const params = new URLSearchParams({ limit: String(ACTIVITY_PAGE_SIZE), order: order.value });
  if (after) params.set("after", after);
  if (proto.value) params.set("proto", proto.value);
  if (action.value) params.set("action", action.value);
  if (result.value === "problems") params.set("result", "failed");
  if (result.value === "succeeded") params.set("result", "succeeded");
  if (origin.value !== "all") params.set("origin", origin.value);
  return `/activity?${params}`;
}

// The answer of the latest request alone counts: a filter changed while a page loads makes it stale.
let asked = 0;

/** Reads the first page again, with the filters as they are now, or the next one after those loaded. */
async function load(more = false) {
  const ticket = ++asked;
  loading.value = true;
  error.value = "";
  try {
    const page = await api<ActivityPage>(query(more ? next.value : null));
    if (ticket !== asked) return;
    entries.value = more ? [...(entries.value ?? []), ...page.entries] : page.entries;
    next.value = page.next;
    counts.value = page.counts;
    facets.value = page.facets;
  } catch (caught) {
    if (ticket === asked) error.value = errorMessage(caught);
  }
  if (ticket === asked) loading.value = false;
}

async function loadDays() {
  try {
    days.value = await api<ActivityDays>("/activity/days");
  } catch (caught) {
    error.value = errorMessage(caught);
  }
}

watch([proto, action, result, origin, order], () => void load());
onMounted(() => {
  void loadDays();
  void load();
});

/** A Proto in the filter: the Nursery and "No Proto" by their names. */
function protoName(name: string): string {
  return name === NO_PROTO ? t("activity.noProto") : name === NURSERY ? "Nursery" : name;
}

/** The head of a day of the journal: "Today · Friday 23 October", "Yesterday · Thursday 22", "Wednesday 21 October". */
function dayLabel(day: string): string {
  const format = (options: Intl.DateTimeFormatOptions) => new Date(noonOf(day)).toLocaleDateString(currentLocale(), { ...options, timeZone: "UTC" });
  const today = days.value?.today;
  if (day === today) return t("activityPage.today", { date: format({ weekday: "long", day: "numeric", month: "long" }) });
  if (today && day === dayBefore(today)) return t("activityPage.yesterday", { date: format({ weekday: "long", day: "numeric" }) });
  return format({ weekday: "long", day: "numeric", month: "long" });
}

/**
 * How many entries a day of the journal holds: the count of the server without a filter; under one, those loaded, the
 * last day loaded perhaps cut by the page ("12+ entries").
 */
function dayCount(day: string, loaded: number, last: boolean): string {
  const counted = filtered.value ? undefined : days.value?.days.find((candidate) => candidate.day === day)?.count;
  if (counted !== undefined && counted >= loaded) return t("activity.count", { n: counted }, counted);
  if (last && next.value) return t("activityPage.countMore", { n: loaded });
  return t("activity.count", { n: loaded }, loaded);
}

/** The segments of the result, each with how many entries it keeps under the other filters. */
const results = computed(() => [
  { value: "all", label: t("activityPage.resultAll"), n: counts.value?.all },
  { value: "problems", label: t("activityPage.resultProblems"), n: counts.value?.failed },
  { value: "succeeded", label: t("activityPage.resultDone"), n: counts.value?.succeeded },
]);

/** The origins the journal holds, and the one chosen even when it no longer does. */
const origins = computed(() => {
  const present = facets.value.origins;
  return origin.value !== "all" && !present.includes(origin.value) ? [...present, origin.value] : present;
});

/** The Protos and the actions the journal holds, and those chosen even when it no longer does. */
const protoOptions = computed(() => (proto.value && !facets.value.protos.includes(proto.value) ? [...facets.value.protos, proto.value] : facets.value.protos));
const actionOptions = computed(() => (action.value && !facets.value.actions.includes(action.value) ? [...facets.value.actions, action.value] : facets.value.actions));

/** An action in its filter: its verb and the kind of what it is on, as Activity names them. */
function actionOption(name: ActivityAction): string {
  if (name === "docker") return "Docker";
  if (name === "nebula") return "nebula";
  const kind = name.startsWith("session-")
    ? t("session.label")
    : name.startsWith("code-server-")
      ? "code-server"
      : name.startsWith("pulsars-")
        ? t("activity.subjects.allPulsars")
        : name.startsWith("pulsar-")
          ? "Pulsar"
          : name.startsWith("volume")
            ? t("volumes.title")
            : name === "docker-clean"
              ? "Docker"
              : name === "expose" || name === "unexpose"
                ? "Preview"
                : name.startsWith("guest") || name.startsWith("sharing-")
                  ? t("activity.guest")
                  : name.startsWith("skill-")
                    ? "Skill"
                    : name.startsWith("config-")
                      ? "Claude"
                      : name.startsWith("privileged-")
                        ? "Privileged Proto"
                        : name.startsWith("env-") || name.startsWith("blueprint-")
                          ? t("variables.title")
                          : name.startsWith("chart-")
                            ? "Chart"
                            : name.startsWith("install-")
                              ? t("repositories.stepNames." + name.slice("install-".length))
                              : "Proto";
  return `${actionVerb(name)} · ${kind}`;
}

const selectClass =
  "h-10 min-w-0 rounded-lg border-0 bg-transparent px-3 text-[13px] font-medium text-ink shadow-[inset_0_0_0_1px_var(--line)] outline-none focus-visible:ring-2 focus-visible:ring-highlight";
const pillClass =
  "h-[34px] gap-2 rounded-full px-3 text-[13px] font-medium text-mute shadow-[inset_0_0_0_1px_var(--line)] data-[state=on]:bg-strong data-[state=on]:text-on-strong data-[state=on]:shadow-none";
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-6 pb-6 md:gap-9">
    <header class="flex max-w-[820px] flex-col gap-3">
      <span class="eq-label">{{ t("activityPage.eyebrow") }}</span>
      <h1 class="m-0 font-display text-[38px] leading-none font-semibold tracking-[-0.035em] md:text-[56px]">
        <template v-if="week">
          {{ t("activityPage.headlineActions", { n: week.actions }, week.actions) }}
          <span :class="week.refusals > 0 ? 'text-bad' : 'text-mute'">{{ t("activityPage.headlineRefused", { n: week.refusals }, week.refusals) }}</span>
        </template>
        <template v-else>{{ t("activity.title") }}</template>
      </h1>
      <p class="m-0 text-[15px] leading-normal text-mute">{{ t("activityPage.description") }}</p>
    </header>
    <p v-if="error" class="text-sm text-bad" role="alert">{{ error }}</p>

    <section class="flex flex-col gap-3.5" aria-labelledby="activity-year">
      <SectionHeader id="activity-year" :index="1" :title="String(days ? days.today.slice(0, 4) : new Date().getFullYear())">
        <template #meta><span class="font-sans text-sm text-mute normal-case">{{ t("activityPage.dayByDay") }}</span></template>
      </SectionHeader>
      <ActivityCalendar v-if="days" :days="days" />
      <Skeleton v-else class="h-32 w-full" />
    </section>

    <section class="flex flex-col gap-1.5" aria-labelledby="activity-journal">
      <div class="flex flex-wrap items-center gap-2.5 pb-2.5">
        <SectionHeader id="activity-journal" :index="2" :title="t('activityPage.journal')" class="mr-2 basis-full sm:basis-auto" />
        <select v-model="proto" :class="selectClass" class="min-w-[calc(50%-5px)] flex-1 sm:min-w-0 sm:flex-none" :aria-label="t('activity.filterProto')">
          <option value="">{{ t("activityPage.everyProto") }}</option>
          <option v-for="option in protoOptions" :key="option" :value="option">{{ protoName(option) }}</option>
        </select>
        <select v-model="action" :class="selectClass" class="min-w-[calc(50%-5px)] flex-1 sm:max-w-64 sm:min-w-0 sm:flex-none" :aria-label="t('activity.filterAction')">
          <option value="">{{ t("activityPage.everyAction") }}</option>
          <option v-for="option in actionOptions" :key="option" :value="option">{{ actionOption(option) }}</option>
        </select>
        <Button
          variant="outline"
          class="ml-auto"
          :aria-label="t('activityPage.sortLabel', { order: order === 'newest' ? t('activityPage.newestFirst') : t('activityPage.oldestFirst') })"
          @click="order = order === 'newest' ? 'oldest' : 'newest'"
        >
          {{ order === "newest" ? t("activityPage.newestFirst") : t("activityPage.oldestFirst") }}
          <ArrowDown v-if="order === 'newest'" aria-hidden="true" />
          <ArrowUp v-else aria-hidden="true" />
        </Button>
      </div>
      <div class="flex flex-wrap gap-x-5 gap-y-3.5 pb-1.5">
        <ToggleGroup
          type="single"
          class="flex-wrap justify-start"
          :model-value="result"
          :aria-label="t('activity.filterResult')"
          @update:model-value="(value) => value && (result = value as typeof result)"
        >
          <ToggleGroupItem v-for="item in results" :key="item.value" :value="item.value" :class="pillClass">
            {{ item.label }}
            <span v-if="item.n !== undefined" class="font-mono text-[11px] opacity-80 tabular-nums">{{ item.n }}</span>
          </ToggleGroupItem>
        </ToggleGroup>
        <ToggleGroup
          v-if="origins.length > 1 || origin !== 'all'"
          type="single"
          class="flex-wrap justify-start"
          :model-value="origin"
          :aria-label="t('activityPage.everyOrigin')"
          @update:model-value="(value) => value && (origin = value as typeof origin)"
        >
          <ToggleGroupItem value="all" :class="pillClass">{{ t("activityPage.everyOrigin") }}</ToggleGroupItem>
          <ToggleGroupItem v-for="item in origins" :key="item" :value="item" :class="pillClass">{{ t(`activityPage.originFilters.${item}`) }}</ToggleGroupItem>
        </ToggleGroup>
      </div>

      <div v-if="entries === null && !error" class="flex flex-col gap-2 pt-4">
        <Skeleton v-for="index in 8" :key="index" class="h-12 w-full" />
      </div>
      <div v-else-if="entries?.length === 0 && !filtered" class="flex flex-col items-center gap-3 border-y border-line py-12 text-center">
        <component :is="ICONS.activity" class="size-10 text-mute" aria-hidden="true" />
        <p class="max-w-md text-sm text-mute">{{ t("activity.empty") }}</p>
      </div>
      <p v-else-if="entries?.length === 0" class="border-y border-line py-10 text-center text-sm text-mute">{{ t("activity.noMatch") }}</p>
      <div v-else-if="entries" class="border-b border-line" :aria-busy="loading">
        <section v-for="(group, index) in groups" :key="group.day" :aria-labelledby="`activity-day-${group.day}`">
          <div class="flex items-baseline gap-3 pt-[22px] pb-2">
            <h3 :id="`activity-day-${group.day}`" class="m-0 font-display text-lg leading-none font-semibold first-letter:uppercase">{{ dayLabel(group.day) }}</h3>
            <span class="eq-mono text-xs text-faint">{{ dayCount(group.day, group.entries.length, index === groups.length - 1) }}</span>
          </div>
          <ul role="list" class="m-0 list-none p-0">
            <JournalEntry v-for="entry in group.entries" :key="entry.id" :entry="entry" :timezone="timezone" />
          </ul>
        </section>
      </div>

      <div class="flex flex-wrap items-center justify-between gap-2 pt-2 text-[13px] text-faint">
        <span>{{ t("activityPage.noValues") }}</span>
        <Button v-if="next" variant="outline" class="h-[34px]" :disabled="loading" @click="load(true)">
          {{ t("activityPage.loadMore", { n: ACTIVITY_PAGE_SIZE }) }}
        </Button>
      </div>
    </section>
  </div>
</template>
