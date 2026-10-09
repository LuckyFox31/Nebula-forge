<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { MemoryStick, TriangleAlert } from "@lucide/vue";
import { memoryAlert, type Proto } from "../../../shared/protos";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatBytes, formatShare } from "@/lib/format";
import { useActionsStore } from "@/stores/actions";

// The memory of a Proto, its Claude session and its containers together (ADR 0032): what they use under its ceiling,
// whether it reached it, and its ceiling, its own or the default one of every Proto, set here.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const actions = useActionsStore();
const GB = 1e9;
const memory = computed(() => props.proto.memory);
const alert = computed(() => memoryAlert(memory.value));
const busy = computed(() => actions.running(props.proto.name));
const share = computed(() => {
  const { used, limit } = memory.value ?? { used: null, limit: null };
  return used !== null && limit ? Math.min(used / limit, 1) : 0;
});
// The ceiling typed, in GB as the sizes are shown: 1 GB at least, above the smallest ceiling the CLI accepts.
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

function save() {
  if (wanted.value !== null) void actions.run(props.proto.name, "memory-limit", null, { memory: wanted.value });
}

function reset() {
  void actions.run(props.proto.name, "memory-limit", null, { memory: null });
}
</script>

<template>
  <Card v-if="memory" class="gap-3 card-elevated" :class="alert ? 'border-warning/40' : ''">
    <CardHeader class="grid gap-1">
      <CardTitle class="flex items-center gap-2">
        <MemoryStick class="size-4 text-muted-foreground" aria-hidden="true" />
        {{ t("memory.title") }}
      </CardTitle>
      <CardDescription>{{ t("memory.description") }}</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-3">
      <div v-if="memory.limit" class="grid gap-1.5">
        <div class="flex flex-wrap items-baseline justify-between gap-2 text-sm">
          <span class="font-medium tabular-nums">
            {{ memory.used === null ? t("memory.nothingRuns") : t("memory.used", { used: formatBytes(memory.used), limit: formatBytes(memory.limit) }) }}
          </span>
          <span v-if="memory.used !== null" class="text-muted-foreground tabular-nums">{{ formatShare(memory.used, memory.limit) }}</span>
        </div>
        <div
          class="h-2 overflow-hidden rounded-full bg-muted"
          role="meter"
          :aria-label="t('memory.title')"
          :aria-valuenow="memory.used ?? 0"
          aria-valuemin="0"
          :aria-valuemax="memory.limit"
        >
          <div class="h-full rounded-full transition-[width]" :class="alert ? 'bg-warning' : 'bg-primary'" :style="{ width: `${share * 100}%` }" />
        </div>
      </div>
      <p v-if="alert" class="flex items-start gap-2 rounded-md border border-warning/40 bg-warning/10 p-3 text-sm">
        <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
        <span>{{ alert === "killed" ? t("memory.killed", { count: memory.oom_kills }, memory.oom_kills) : t("memory.near") }}</span>
      </p>
      <p class="text-sm text-muted-foreground">
        {{
          memory.custom
            ? t("memory.own", { default: memory.default ? formatBytes(memory.default) : "–" })
            : t("memory.default")
        }}
      </p>
      <form class="flex flex-wrap items-end gap-2" @submit.prevent="save">
        <div class="grid gap-1.5">
          <Label :for="`memory-${proto.name}`">{{ t("memory.ceiling") }}</Label>
          <Input :id="`memory-${proto.name}`" v-model="typed" inputmode="decimal" class="w-28" :disabled="busy" />
        </div>
        <Button type="submit" size="sm" :disabled="busy || wanted === null || wanted === memory.limit">{{ t("memory.save") }}</Button>
        <Button v-if="memory.custom" type="button" variant="outline" size="sm" :disabled="busy" @click="reset">{{ t("memory.reset") }}</Button>
      </form>
    </CardContent>
  </Card>
</template>
