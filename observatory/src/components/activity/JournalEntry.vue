<script setup lang="ts">
import { computed, ref } from "vue";
import { Translation, useI18n } from "vue-i18n";
import { type ActivityEntry, type ActivityOrigin, isRefusal } from "../../../shared/activity";
import { actionSubject, actionVerb } from "@/lib/activity";
import { formatMoment } from "@/lib/format";
import { currentLocale } from "@/i18n";

// An entry of the journal of the Activity page (spec #195, mockup Activity): its time, who asked (a coloured square and
// a word), the action with its verb in bold, the reason of a request for a Privileged Proto, and its result in a chip;
// a failure or a refusal stands on a soft red, and its message unfolds under "Why?". On a phone, the time, the origin
// and the result share the first line, the action takes the second; between, the origin steps out.
const props = defineProps<{
  entry: ActivityEntry;
  /** The time zone of the server, which the journal is grouped by days in. */
  timezone: string;
}>();
const { t } = useI18n();
const open = ref(false);

/** The colour of the square of each origin, as in the mockup: the owner in ink, the enclosures in the accent and the sky. */
const ORIGIN_COLOURS: Record<ActivityOrigin, string> = {
  observatory: "bg-ink",
  cli: "bg-mute",
  eyepiece: "bg-link",
  docker: "bg-warn",
  session: "bg-highlight",
  "code-server": "bg-highlight",
  nursery: "bg-sky-4",
  pulse: "bg-sky-3",
  blueprint: "bg-sky-2",
};

const refused = computed(() => isRefusal(props.entry));
const result = computed(() =>
  props.entry.result === "succeeded"
    ? { label: t("activityPage.done"), tone: "text-ok shadow-[inset_0_0_0_1px_var(--ok)]" }
    : { label: refused.value ? t("activityPage.refused") : t("activityPage.failed"), tone: "text-bad shadow-[inset_0_0_0_1px_var(--bad)]" },
);
const time = computed(() =>
  new Date(props.entry.at).toLocaleTimeString(currentLocale(), { hour: "2-digit", minute: "2-digit", timeZone: props.timezone }),
);
const errorId = computed(() => `activity-error-${props.entry.id}`);
</script>

<template>
  <li
    class="-mx-3 grid grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-x-2.5 gap-y-2 border-t border-line px-3 py-3.5 md:grid-cols-[56px_minmax(0,1fr)_auto] md:gap-4 xl:grid-cols-[64px_140px_minmax(0,1fr)_auto]"
    :class="{ 'bg-bad-soft': props.entry.result === 'failed' }"
  >
    <time class="col-start-1 row-start-1 pt-0.5 eq-mono text-faint tabular-nums" :datetime="new Date(props.entry.at).toISOString()" :title="formatMoment(props.entry.at)">{{ time }}</time>
    <span class="col-start-2 row-start-1 inline-flex items-center gap-2 pt-0.5 text-[13px] text-mute md:hidden xl:inline-flex">
      <span class="size-2 shrink-0" :class="ORIGIN_COLOURS[props.entry.origin]" aria-hidden="true" />
      {{ t(`activityPage.origins.${props.entry.origin}`) }}
    </span>
    <div class="col-span-3 row-start-2 flex min-w-0 flex-col gap-1 md:col-span-1 md:col-start-2 md:row-start-1 xl:col-start-3">
      <Translation keypath="activity.label" tag="p" scope="global" class="m-0 text-[15px] leading-snug break-words">
        <template #verb><b class="font-semibold">{{ actionVerb(props.entry.action) }}</b></template>
        <template #subject>{{ actionSubject(props.entry) }}</template>
      </Translation>
      <p v-if="props.entry.reason" class="m-0 text-[13px] break-words text-mute">{{ t("privileged.reason", { reason: props.entry.reason }) }}</p>
      <pre
        v-if="props.entry.error && open"
        :id="errorId"
        class="mt-2 rounded-md bg-raise-2 px-3 py-2.5 font-mono text-[12.5px] leading-relaxed break-words whitespace-pre-wrap text-bad"
      >{{ props.entry.error }}</pre>
    </div>
    <div class="col-start-3 row-start-1 flex items-center justify-end gap-1 xl:col-start-4">
      <span class="inline-flex h-[22px] items-center rounded-sm px-[7px] font-mono text-[10.5px] leading-none font-medium tracking-[0.06em] whitespace-nowrap uppercase" :class="result.tone">
        {{ result.label }}
      </span>
      <button
        v-if="props.entry.error"
        type="button"
        class="inline-flex h-11 items-center rounded-lg px-2 text-xs font-medium text-mute outline-none hover:bg-raise-2 hover:text-ink focus-visible:ring-2 focus-visible:ring-highlight md:h-7"
        :aria-expanded="open"
        :aria-controls="open ? errorId : undefined"
        @click="open = !open"
      >
        {{ open ? t("activityPage.hide") : t("activityPage.why") }}
      </button>
    </div>
  </li>
</template>
