<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { TriangleAlert } from "@lucide/vue";
import { memoryAlert, type Proto } from "../../../shared/protos";
import CellGauge from "@/components/equinox/CellGauge.vue";
import MonoLabel from "@/components/equinox/MonoLabel.vue";
import SideCard from "@/components/proto-page/SideCard.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatBytes } from "@/lib/format";
import { useActionsStore } from "@/stores/actions";

// The memory of a Proto, its Claude session and its containers together (ADR 0032), in a card of its Overview (spec
// #195, mockup Proto): what they use against its ceiling in ten cells, whether it reached it, and its ceiling, its own
// or the default one of every Proto, set here (in GB, as the sizes are shown) or set back to the default.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const actions = useActionsStore();
const GB = 1e9;
const memory = computed(() => props.proto.memory);
const alert = computed(() => memoryAlert(memory.value));
const busy = computed(() => actions.running(props.proto.name));
const inputId = computed(() => `memory-${props.proto.name}`);
// The ceiling typed, in GB: 1 GB at least, above the smallest ceiling the CLI accepts.
const typed = ref("");
watch(
  () => memory.value?.limit,
  (limit) => (typed.value = limit ? String(Math.round((limit / GB) * 10) / 10) : ""),
  { immediate: true },
);
const wanted = computed(() => {
  const value = Number(typed.value.replace(",", "."));
  return Number.isFinite(value) && value >= 1 ? Math.round(value * GB) : null;
});
/** "1.5 of 4 GB": what it uses against its ceiling. */
const usedLabel = computed(() => {
  const { used, limit } = memory.value ?? { used: null, limit: null };
  if (!limit) return "";
  return used === null ? t("memory.nothingRuns") : t("memory.used", { used: formatBytes(used), limit: formatBytes(limit) });
});

function save() {
  if (wanted.value !== null) void actions.run(props.proto.name, "memory-limit", null, { memory: wanted.value });
}

function reset() {
  void actions.run(props.proto.name, "memory-limit", null, { memory: null });
}
</script>

<template>
  <SideCard v-if="memory" id="proto-memory" :title="t('memory.title')">
    <template v-if="usedLabel" #aside><span class="eq-mono text-mute tabular-nums">{{ usedLabel }}</span></template>
    <CellGauge v-if="memory.limit" :value="memory.used ?? 0" :max="memory.limit" decorative :tone="alert === 'killed' ? 'bad' : undefined" />
    <p v-if="alert" class="m-0 flex items-start gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="status">
      <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warn" aria-hidden="true" />
      <span>{{ alert === "killed" ? t("memory.killed", { count: memory.oom_kills }, memory.oom_kills) : t("memory.near") }}</span>
    </p>
    <p class="m-0 text-[13px] leading-normal text-mute">{{ t("memory.description") }}</p>
    <form class="flex flex-wrap items-center gap-2" @submit.prevent="save">
      <MonoLabel as="label" :for="inputId">{{ t("memory.ceiling") }}</MonoLabel>
      <Input :id="inputId" v-model="typed" inputmode="decimal" class="w-[70px] text-right max-md:h-11" :disabled="busy" />
      <span class="text-[13px] text-mute">{{ t("memory.unit") }}</span>
      <Button type="submit" variant="outline" class="ml-auto max-md:h-11" :disabled="busy || wanted === null || wanted === memory.limit">{{ t("memory.save") }}</Button>
    </form>
    <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
      <span class="text-xs text-faint">
        {{ memory.custom ? t("memory.own", { default: memory.default ? formatBytes(memory.default) : "–" }) : t("memory.default") }}
      </span>
      <Button v-if="memory.custom" type="button" variant="link" class="text-xs" :disabled="busy" @click="reset">{{ t("memory.reset") }}</Button>
    </div>
  </SideCard>
</template>
