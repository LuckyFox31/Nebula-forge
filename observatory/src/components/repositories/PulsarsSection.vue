<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { ShieldAlert } from "@lucide/vue";
import type { BlueprintPulsar } from "../../../shared/blueprint";
import ReviewSection from "@/components/repositories/ReviewSection.vue";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { scheduleInWords } from "@/lib/schedule-words";
import { useSessionStore } from "@/stores/session";

// Section 04 of the review screen (spec #174, spec #195): what a Blueprint declares that acts on its own. Its Pulsars,
// each shown whole (kind, Planning in words in the time zone of this Nebula, its command or its prompt) with a box to
// enable it, the others created paused; then its request for a Privileged Proto with its reason, which the installation
// only makes, never grants (ADR 0030).
defineProps<{
  /** The name of the Proto to be. */
  name: string;
  pulsars: BlueprintPulsar[];
  privileged: { reason: string } | null;
  locked?: boolean;
}>();
const enabled = defineModel<string[]>("enabled", { required: true });

const { t } = useI18n();
const session = useSessionStore();

function toggle(pulsar: string, on: boolean | "indeterminate") {
  const others = enabled.value.filter((each) => each !== pulsar);
  enabled.value = on === true ? [...others, pulsar] : others;
}
</script>

<template>
  <ReviewSection :index="4" :title="t('repositories.sections.pulsars')" id="review-pulsars" :locked="locked">
    <template #meta>{{ session.timezone ? t("repositories.pulsarsMeta", { zone: session.timezone }) : t("repositories.pulsarsMetaNoZone") }}</template>
    <p v-if="pulsars.length === 0" class="text-sm text-mute">{{ t("repositories.noPulsars") }}</p>
    <ul v-else class="flex flex-col">
      <li v-for="pulsar in pulsars" :key="pulsar.name" class="flex items-start gap-3 border-t border-line py-3 first:border-t-0">
        <Checkbox
          :id="`pulsar-${pulsar.name}`"
          class="mt-0.5"
          :model-value="enabled.includes(pulsar.name)"
          :aria-describedby="`pulsar-${pulsar.name}-what`"
          @update:model-value="(on) => toggle(pulsar.name, on)"
        />
        <div class="flex min-w-0 flex-1 flex-col gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <b class="font-display text-[15px] leading-none font-semibold break-all">{{ pulsar.name }}</b>
            <Badge :variant="pulsar.kind === 'claude' ? 'highlight' : 'outline'">{{ t(`pulsars.kinds.${pulsar.kind}`) }}</Badge>
            <span class="text-[13px] text-mute">
              {{ scheduleInWords(pulsar.schedule) ?? pulsar.schedule }}
            </span>
            <label :for="`pulsar-${pulsar.name}`" class="ml-auto cursor-pointer text-[13px] text-faint">{{ t("repositories.enablePulsar") }}</label>
          </div>
          <span :id="`pulsar-${pulsar.name}-what`" class="sr-only">{{ pulsar.kind === "claude" ? t("repositories.pulsarPrompt") : t("repositories.pulsarCommand") }}</span>
          <pre class="m-0 overflow-x-auto rounded-md bg-raise-2 px-3 py-2.5 font-mono text-[12.5px] leading-relaxed whitespace-pre-wrap text-ink wrap-anywhere">{{
            pulsar.kind === "claude" ? pulsar.prompt : pulsar.command
          }}</pre>
        </div>
      </li>
    </ul>

    <div v-if="privileged" class="flex gap-3 rounded-[14px] p-4 shadow-[inset_0_0_0_1px_var(--highlight)]">
      <ShieldAlert class="mt-0.5 size-[18px] shrink-0 text-highlight" aria-hidden="true" />
      <span class="flex flex-col gap-1.5">
        <span class="text-sm font-semibold">{{ t("repositories.privileged") }}</span>
        <span class="text-[13px] leading-normal text-mute">
          “{{ privileged.reason }}” {{ t("repositories.privilegedDescription", { name }) }}
        </span>
      </span>
    </div>
  </ReviewSection>
</template>
