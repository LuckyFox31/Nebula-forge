<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { PulseSummary } from "../../../shared/pulsars";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatDuration, formatMoment } from "@/lib/format";
import { pulseStatusLabel } from "@/lib/pulses";
import { toneOf } from "@/lib/status";

// The Pulses of a Pulsar as a frieze, oldest on the left: one bar each, its colour its status, its
// height its duration. A series of failures shows at a glance; each bar opens its report.
const props = defineProps<{ pulses: PulseSummary[]; selected?: string | null }>();
const emit = defineEmits<{ open: [id: string] }>();
const { t } = useI18n();
const ordered = computed(() => [...props.pulses].reverse());
const longest = computed(() => Math.max(1, ...props.pulses.map((pulse) => pulse.duration)));
const colors = { success: "bg-success", warning: "bg-warning", danger: "bg-destructive", muted: "bg-muted-foreground/40" };
const height = (pulse: PulseSummary) => `${Math.max(18, Math.sqrt(pulse.duration / longest.value) * 100)}%`;
</script>

<template>
  <div class="flex h-20 items-end gap-1 overflow-x-auto pb-1" role="list" :aria-label="t('pulsars.pulses')">
    <Tooltip v-for="pulse in ordered" :key="pulse.id">
      <TooltipTrigger as-child>
        <button
          type="button"
          role="listitem"
          class="flex h-full w-3 min-w-3 shrink-0 items-end rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring sm:w-3.5"
          :aria-label="`${pulseStatusLabel(pulse.status)}, ${formatMoment(pulse.started)}, ${formatDuration(pulse.duration)}`"
          @click="emit('open', pulse.id)"
        >
          <span
            class="w-full rounded-sm transition-[height,opacity] hover:opacity-80"
            :class="[colors[toneOf(pulse.status)], selected === pulse.id ? 'ring-2 ring-ring ring-offset-1 ring-offset-background' : '']"
            :style="{ height: height(pulse) }"
          />
        </button>
      </TooltipTrigger>
      <TooltipContent>
        <p class="font-medium">{{ pulseStatusLabel(pulse.status) }}</p>
        <p>{{ formatMoment(pulse.started) }} · {{ formatDuration(pulse.duration) }}</p>
      </TooltipContent>
    </Tooltip>
  </div>
</template>
