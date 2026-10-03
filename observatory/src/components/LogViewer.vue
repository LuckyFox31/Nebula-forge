<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, Pause, Play, RotateCw } from "@lucide/vue";
import LiveDot from "@/components/LiveDot.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useLogStream } from "@/lib/log-stream";
import { filterLines } from "@/lib/logs";

// The logs of a service, live, read on a phone as well as on a Mac: a text filter, a pause, and the
// newest lines kept in view unless scrolled up to older ones.
const props = defineProps<{ proto: string; service: string }>();
const { t } = useI18n();

const logs = useLogStream(props.proto, props.service);
const filter = ref("");
const shown = computed(() => filterLines(logs.lines.value, filter.value));
const box = ref<HTMLElement | null>(null);
// Whether the newest line is in view: new lines then keep it so.
const atEnd = ref(true);
// How close to the end counts as at the end, in pixels: a finger rarely stops exactly there.
const END_MARGIN = 32;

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
      return logs.paused.value ? t("logs.paused", { n: logs.pending.value.length }, logs.pending.value.length) : t("logs.live");
  }
});
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <div class="flex flex-wrap items-center gap-2">
      <Input
        v-model="filter"
        type="search"
        :placeholder="t('logs.filter')"
        :aria-label="t('logs.filterLabel')"
        autocapitalize="off"
        autocomplete="off"
        spellcheck="false"
        class="min-w-0 flex-1 basis-40"
      />
      <Button v-if="logs.paused.value" variant="outline" @click="logs.resume()">
        <Play aria-hidden="true" />
        {{ t("logs.resume") }}
      </Button>
      <Button v-else variant="outline" :disabled="logs.state.value !== 'live'" @click="logs.pause()">
        <Pause aria-hidden="true" />
        {{ t("logs.pause") }}
      </Button>
    </div>

    <div class="flex flex-wrap items-center gap-2 text-sm" :class="logs.state.value === 'failed' ? 'text-destructive' : 'text-muted-foreground'">
      <LoaderCircle
        v-if="logs.state.value === 'connecting' || logs.state.value === 'reconnecting'"
        class="size-4 animate-spin"
        aria-hidden="true"
      />
      <LiveDot v-else-if="logs.state.value === 'live' && !logs.paused.value" state="running" />
      <span class="break-words whitespace-pre-line" :role="logs.state.value === 'failed' ? 'alert' : 'status'">{{ status }}</span>
      <span v-if="filter.trim()">· {{ t("logs.filtered", { shown: shown.length, total: logs.lines.value.length }) }}</span>
      <Button
        v-if="logs.state.value === 'ended' || logs.state.value === 'failed'"
        variant="outline"
        size="sm"
        @click="logs.restart()"
      >
        <RotateCw aria-hidden="true" />
        {{ t("logs.readAgain") }}
      </Button>
    </div>

    <div
      ref="box"
      class="min-h-48 flex-1 overflow-y-auto overscroll-contain rounded-md border bg-muted/40 p-2 font-mono text-xs leading-relaxed"
      tabindex="0"
      :aria-label="t('logs.label', { service })"
      @scroll.passive="onScroll"
    >
      <p v-if="shown.length === 0 && logs.state.value === 'live'" class="text-muted-foreground">
        {{ filter.trim() ? t("logs.noMatch") : t("logs.noLines") }}
      </p>
      <!-- A long line goes on indented, so that each line reads apart on a narrow screen. -->
      <div v-for="(line, index) in shown" :key="index" class="-indent-4 pl-4 break-all whitespace-pre-wrap">{{ line || " " }}</div>
    </div>
  </div>
</template>
