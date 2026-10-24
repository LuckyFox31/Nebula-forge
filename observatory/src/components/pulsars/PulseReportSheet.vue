<script setup lang="ts">
import { ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { GitPullRequest } from "@lucide/vue";
import type { PulseReport, PulseSummary } from "../../../shared/pulsars";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { formatDuration, formatMoment } from "@/lib/format";
import { pulseStatusLabel } from "@/lib/pulses";

// The report of a Pulse in a side panel: read without leaving the list of the Pulses. Its output stays as the
// command or Claude wrote it.
const props = defineProps<{ pulse: PulseSummary | null }>();
const emit = defineEmits<{ close: [] }>();
const { t } = useI18n();
const report = ref<PulseReport | null>(null);
const error = ref("");

watch(
  () => props.pulse?.id,
  async (id) => {
    report.value = null;
    error.value = "";
    if (!id) return;
    try {
      const answer = (await api<{ pulse: PulseReport }>(`/pulses/${encodeURIComponent(id)}`)).pulse;
      if (props.pulse?.id === id) report.value = answer;
    } catch (caught) {
      if (props.pulse?.id === id) error.value = errorMessage(caught);
    }
  },
  { immediate: true },
);
</script>

<template>
  <Sheet :open="pulse !== null" @update:open="(open) => !open && emit('close')">
    <SheetContent class="w-full gap-0 sm:max-w-xl">
      <template v-if="pulse">
        <SheetHeader class="border-b border-line">
          <SheetTitle class="flex items-center gap-2">
            {{ t("pulsars.report") }}
            <StateBadge :state="pulse.status" :label="pulseStatusLabel(pulse.status)" />
          </SheetTitle>
          <SheetDescription class="font-mono text-xs break-all">{{ pulse.id }}</SheetDescription>
        </SheetHeader>
        <div class="grid min-h-0 flex-1 content-start gap-4 overflow-y-auto p-4 text-sm">
          <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
            <dt class="eq-label self-center">{{ t("pulsars.status") }}</dt>
            <dd>{{ pulseStatusLabel(pulse.status) }}<template v-if="pulse.reason">: {{ pulse.reason }}</template></dd>
            <dt class="eq-label self-center">{{ t("pulsars.started") }}</dt>
            <dd>{{ formatMoment(pulse.started) }}</dd>
            <dt class="eq-label self-center">{{ t("pulsars.duration") }}</dt>
            <dd class="tabular-nums">{{ formatDuration(pulse.duration) }}</dd>
            <template v-if="pulse.turns !== null">
              <dt class="eq-label self-center">{{ t("pulsars.turnsLabel") }}</dt>
              <dd class="tabular-nums">{{ pulse.turns }}</dd>
            </template>
            <template v-if="pulse.exit_code !== null">
              <dt class="eq-label self-center">{{ t("pulsars.exitCodeLabel") }}</dt>
              <dd class="tabular-nums">{{ pulse.exit_code }}</dd>
            </template>
            <template v-if="pulse.clone">
              <dt class="eq-label self-center">{{ t("pulsars.clone") }}</dt>
              <dd class="break-all"><code class="text-xs">{{ pulse.clone }}</code></dd>
            </template>
          </dl>
          <Button v-if="pulse.pull_request" as="a" :href="pulse.pull_request" target="_blank" rel="noopener noreferrer" variant="outline" size="sm" class="w-fit">
            <GitPullRequest />
            {{ t("pulsars.pullRequest") }}
          </Button>
          <p v-if="error" class="text-bad" role="alert">{{ error }}</p>
          <Skeleton v-else-if="!report" class="h-48 w-full" />
          <div v-else-if="report.output" class="grid gap-1.5">
            <h3 class="font-medium">{{ pulse.kind === "claude" ? t("pulsars.finalMessage") : t("pulsars.endOfOutput") }}</h3>
            <pre class="overflow-auto rounded-xl border border-line bg-raise-2 p-3 font-mono text-xs break-words whitespace-pre-wrap">{{ report.output }}</pre>
          </div>
          <p v-else class="text-mute">{{ t("pulsars.noOutput") }}</p>
        </div>
      </template>
    </SheetContent>
  </Sheet>
</template>
