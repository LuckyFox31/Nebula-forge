<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { PlanHook, PlanMarketplace, PlanPlugin } from "../../../shared/repositories";
import ReviewSection from "@/components/repositories/ReviewSection.vue";

// Section 05 of the review screen (spec #195): what the Claude settings of the repository enable, which runs in the
// enclosure of the Proto as soon as its session opens: its hooks with what each runs, its plugins and marketplaces, drawn
// as a warning; then what could not be read (a file that is no JSON, a symbolic link never followed).
const props = defineProps<{
  name: string;
  hooks: PlanHook[];
  plugins: PlanPlugin[];
  marketplaces: PlanMarketplace[];
  /** What could not be read in the repository. */
  errors: string[];
  locked?: boolean;
}>();

const { t } = useI18n();
const any = computed(() => props.hooks.length + props.plugins.length + props.marketplaces.length > 0);
</script>

<template>
  <ReviewSection :index="5" :title="t('repositories.sections.enclosure')" id="review-enclosure" :warn="any" :locked="locked">
    <p v-if="!any" class="text-sm text-mute">{{ t("repositories.noEnclosureCode") }}</p>
    <template v-else>
      <p class="text-sm leading-normal text-mute">{{ t("repositories.warningsDescription", { name }) }}</p>
      <div v-for="(hook, index) in hooks" :key="`hook-${index}`" class="flex flex-col gap-1.5">
        <span class="text-sm">
          <b class="font-semibold">{{ t("repositories.hook", { event: hook.event }) }}</b>
          <template v-if="hook.matcher"> ({{ hook.matcher }})</template>
          <span class="font-mono text-xs text-faint"> · {{ hook.file }}</span>
        </span>
        <pre class="m-0 overflow-x-auto rounded-md bg-raise-2 px-3 py-2.5 font-mono text-[12.5px] leading-relaxed whitespace-pre-wrap text-ink break-all">{{ hook.command }}</pre>
      </div>
      <p v-for="plugin in plugins" :key="`plugin-${plugin.file}-${plugin.plugin}`" class="text-sm">
        <b class="font-semibold">{{ t("repositories.pluginLabel") }}</b> {{ plugin.plugin }}
        <template v-if="!plugin.enabled"> · {{ t("repositories.pluginDisabled") }}</template>
        <span class="font-mono text-xs text-faint"> · {{ plugin.file }}</span>
      </p>
      <p v-for="marketplace in marketplaces" :key="`marketplace-${marketplace.file}-${marketplace.name}`" class="text-sm break-all">
        <b class="font-semibold">{{ t("repositories.marketplaceLabel") }}</b> {{ marketplace.name }}
        <span v-if="marketplace.repository" class="font-mono text-xs text-faint"> · {{ marketplace.repository }}</span>
      </p>
    </template>
    <div v-if="errors.length" class="flex flex-col gap-1 text-sm">
      <p class="font-medium text-bad">{{ t("repositories.unread") }}</p>
      <ul class="flex list-disc flex-col gap-1 pl-5 text-mute">
        <li v-for="(unread, index) in errors" :key="index" class="break-all">{{ unread }}</li>
      </ul>
    </div>
  </ReviewSection>
</template>
