<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, RotateCw } from "@lucide/vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { useLogStream } from "@/lib/log-stream";
import { filterLines, logColumns, readLogLine, type LogLevel } from "@/lib/logs";
import { useSessionStore } from "@/stores/session";

// The logs of a service, live (spec #195, mockup Proto-services), read on a phone as well as on a Mac: its title and
// its health, a text filter, and "Follow": on, the new lines come and the newest stays in view (unless scrolled up to
// older ones); off, they wait aside, counted, until it is on again. The lines are drawn on a dark panel in both
// themes, as a terminal, each with its time and its level when it starts with them (lib/logs.ts readLogLine), an
// error or a warning tinted; on a phone the level steps out.
const props = defineProps<{ proto: string; service: string; health?: string | null }>();
const { t } = useI18n();
const session = useSessionStore();

const logs = useLogStream(props.proto, props.service);
const filter = ref("");
const shown = computed(() => filterLines(logs.lines.value, filter.value));
const timeZone = computed(() => session.timezone ?? undefined);
const read = computed(() => shown.value.map((line) => readLogLine(line, timeZone.value)));
/** The columns of the lines: the time and the level only when a line has one. */
const columns = computed(() => logColumns(read.value));
const box = ref<HTMLElement | null>(null);
// Whether the newest line is in view: new lines then keep it so.
const atEnd = ref(true);
// How close to the end counts as at the end, in pixels: a finger rarely stops exactly there.
const END_MARGIN = 32;
const titleId = computed(() => `logs-${props.service}`);

/** Following the new lines: off pauses the stream on the page (the lines wait aside), on shows them. */
const follow = computed({
  get: () => !logs.paused.value,
  set: (on: boolean) => (on ? logs.resume() : logs.pause()),
});

function onScroll() {
  const element = box.value!;
  atEnd.value = element.scrollHeight - element.scrollTop - element.clientHeight < END_MARGIN;
}

watch(shown, async () => {
  if (!atEnd.value) return;
  await nextTick();
  if (box.value) box.value.scrollTop = box.value.scrollHeight;
});

const status = computed(() => {
  switch (logs.state.value) {
    case "connecting":
      return t("logs.reading");
    case "reconnecting":
      return t("logs.reconnecting");
    case "ended":
      return t("logs.ended", { service: props.service });
    case "failed":
      return logs.error.value || t("logs.failed");
    default:
      return logs.paused.value ? t("logs.paused", { n: logs.pending.value.length }, logs.pending.value.length) : t("logs.following");
  }
});

/** The chip of a health, by value. */
const HEALTH = { healthy: "ok", unhealthy: "destructive", starting: "warn" } as const;
/** The colour of the level, and of the message, by level, on the dark panel. */
const LEVEL_COLOUR: Record<LogLevel, string> = { info: "text-(--log-info)", warn: "text-(--log-warn)", error: "text-(--log-error)" };
const MESSAGE_COLOUR: Record<LogLevel, string> = { info: "", warn: "text-(--log-warn-text)", error: "text-(--log-error-text)" };
</script>

<template>
  <section class="flex min-w-0 flex-col gap-3.5" :aria-labelledby="titleId">
    <div class="flex flex-wrap items-center gap-2.5">
      <h2 :id="titleId" class="m-0 font-display text-2xl leading-none font-semibold tracking-[-0.02em]">{{ t("logs.label", { service }) }}</h2>
      <Badge v-if="health" :variant="HEALTH[health as keyof typeof HEALTH] ?? 'outline'">{{ t(`proto.health.${health}`, health) }}</Badge>
      <div class="ml-auto flex flex-wrap items-center gap-2 max-sm:w-full">
        <Input
          v-model="filter"
          type="search"
          :placeholder="t('logs.filter')"
          :aria-label="t('logs.filterLabel')"
          autocapitalize="off"
          autocomplete="off"
          spellcheck="false"
          class="w-44 max-sm:h-11 max-sm:min-w-0 max-sm:flex-1"
        />
        <label class="inline-flex items-center gap-2 text-[13px] text-mute">
          {{ t("logs.follow") }}
          <Switch v-model="follow" :disabled="logs.state.value !== 'live'" :aria-label="t('logs.followLabel')" />
        </label>
      </div>
    </div>

    <div class="flex flex-wrap items-center gap-2 text-[13px]" :class="logs.state.value === 'failed' ? 'text-bad' : 'text-mute'">
      <LoaderCircle v-if="logs.state.value === 'connecting' || logs.state.value === 'reconnecting'" class="size-4 animate-spin" aria-hidden="true" />
      <span class="break-words whitespace-pre-line" :role="logs.state.value === 'failed' ? 'alert' : 'status'">{{ status }}</span>
      <span v-if="filter.trim()">· {{ t("logs.filtered", { shown: shown.length, total: logs.lines.value.length }) }}</span>
      <Button v-if="logs.state.value === 'ended' || logs.state.value === 'failed'" variant="outline" size="sm" @click="logs.restart()">
        <RotateCw aria-hidden="true" />
        {{ t("logs.readAgain") }}
      </Button>
    </div>

    <div
      ref="box"
      class="log-panel h-[540px] overflow-y-auto overscroll-contain rounded-[14px] py-3.5 font-mono text-[12.5px] leading-[1.75] outline-none focus-visible:outline-2 focus-visible:outline-highlight max-md:h-[380px]"
      tabindex="0"
      role="log"
      :aria-label="t('logs.label', { service })"
      @scroll.passive="onScroll"
    >
      <p v-if="shown.length === 0 && logs.state.value === 'live'" class="m-0 px-4 text-(--log-time)">
        {{ filter.trim() ? t("logs.noMatch") : t("logs.noLines") }}
      </p>
      <!-- A long line goes on under its message, so that each line reads apart on a narrow screen. -->
      <div
        v-for="(line, index) in read"
        :key="index"
        class="log-line grid gap-2 px-4 hover:bg-white/4"
        :style="{ '--log-columns': columns.phone, '--log-columns-md': columns.wide }"
      >
        <span v-if="columns.time" class="text-(--log-time) tabular-nums">{{ line.time ?? "" }}</span>
        <span v-if="columns.level" class="max-md:hidden" :class="line.level ? LEVEL_COLOUR[line.level] : ''">{{ line.level?.toUpperCase() ?? "" }}</span>
        <span class="break-words whitespace-pre-wrap" :class="line.level ? MESSAGE_COLOUR[line.level] : ''">{{ line.message || " " }}</span>
      </div>
    </div>
  </section>
</template>

<style scoped>
/* The panel of the logs is dark in both themes, as a terminal: its own colours, legible on it (4.5:1 at least). */
.log-panel {
  --log-bg: #0a0918;
  --log-ink: #d6d0ff;
  --log-time: #8a84b5;
  --log-info: #8e80f2;
  --log-warn: #f5b94a;
  --log-error: #ff7a93;
  --log-warn-text: #ffe0a3;
  --log-error-text: #ffb3c0;
  background: var(--log-bg);
  color: var(--log-ink);
  box-shadow: inset 0 0 0 1px rgb(255 255 255 / 0.08);
}
.log-line {
  grid-template-columns: var(--log-columns);
}
@media (min-width: 768px) {
  .log-line {
    grid-template-columns: var(--log-columns-md);
  }
}
</style>
