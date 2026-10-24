<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { ExternalLink, TriangleAlert } from "@lucide/vue";
import type { BlueprintCheck } from "../../../shared/blueprint";
import ReviewSection from "@/components/repositories/ReviewSection.vue";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";

// Section 01 of the review screen (ADR 0033, spec #195): the Blueprint of the repository, valid or not, with a link to read
// it on GitHub, its errors with their lines, the keys it ignores and a newer version, all told; then the switch to install
// the repository without it. Invalid, it can only be installed bare: the switch stays on. Without a Blueprint, the Proto
// is installed bare, and there is nothing to switch.
const props = defineProps<{
  /** The name of the Proto to be. */
  name: string;
  /** The Blueprint as --plan read it, or that of the Proto to run a step again; null without one. */
  blueprint: { path: string; url: string | null; check: BlueprintCheck } | null;
  locked?: boolean;
}>();
const bare = defineModel<boolean>("bare", { required: true });

const { t } = useI18n();
const check = computed(() => props.blueprint?.check ?? null);
</script>

<template>
  <ReviewSection :index="1" :title="t('repositories.sections.blueprint')" id="review-blueprint" :locked="locked">
    <template #meta>
      <span class="inline-flex flex-wrap items-center gap-3">
        <Badge v-if="check?.valid" variant="ok">{{ t("blueprint.valid") }}</Badge>
        <Badge v-else-if="check" variant="destructive">{{ t("blueprint.invalid") }}</Badge>
        <a v-if="blueprint?.url" :href="blueprint.url" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 text-link">
          {{ blueprint.path }}<ExternalLink class="size-3.5" aria-hidden="true" />
          <span class="sr-only">{{ t("repositories.onGitHub") }}</span>
        </a>
      </span>
    </template>

    <p v-if="!blueprint" class="text-sm leading-normal text-mute">{{ t("repositories.noBlueprint") }}</p>
    <template v-else-if="check">
      <p class="text-sm leading-normal text-mute">{{ t("repositories.blueprintDescription", { name }) }}</p>
      <p v-if="check.newer" class="flex items-start gap-2 text-sm text-warn" role="status">
        <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{ t("blueprint.newer", { version: check.version }) }}
      </p>
      <p v-if="check.ignored.length" class="flex items-start gap-2 text-sm text-warn wrap-anywhere">
        <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{ t("blueprint.ignored", { keys: check.ignored.map((ignored) => ignored.key).join(", ") }) }}
      </p>
      <div v-if="!check.valid" class="flex flex-col gap-1.5 text-sm text-bad">
        <p class="font-medium">{{ t("repositories.blueprintInvalid") }}</p>
        <ul class="flex flex-col gap-1" role="alert">
          <li v-for="(error, index) in check.errors" :key="index" class="wrap-anywhere">
            {{ error.line === null ? error.message : t("blueprint.errorLine", { line: error.line, message: error.message }) }}
          </li>
        </ul>
      </div>
      <div class="flex items-center gap-3.5 rounded-[14px] bg-raise-2 px-4 py-3.5">
        <label for="install-bare" class="flex flex-1 cursor-pointer flex-col gap-1">
          <span class="text-sm font-medium">{{ t("repositories.installBare") }}</span>
          <span class="text-[13px] text-mute">{{ t("repositories.installBareHint") }}</span>
        </label>
        <Switch id="install-bare" :disabled="!check.valid" :model-value="bare || !check.valid" @update:model-value="(on: boolean) => (bare = on)" />
      </div>
    </template>
  </ReviewSection>
</template>
