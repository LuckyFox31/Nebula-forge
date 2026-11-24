<script setup lang="ts">
import { useId } from "vue";
import { useI18n } from "vue-i18n";
import { TriangleAlert } from "@lucide/vue";
import { CONNECTION_LEVELS, type ConnectionLevel } from "../../../shared/github";
import { MonoLabel } from "@/components/equinox";

// What a GitHub App may do on the repositories of its account (ADR 0035), chosen when it is connected, or again.
const level = defineModel<ConnectionLevel>({ required: true });
const { t } = useI18n();
const id = useId();
</script>

<template>
  <fieldset class="m-0 grid min-w-0 gap-1 border-0 p-0">
    <legend class="mb-1 p-0"><MonoLabel>{{ t("github.connect.level") }}</MonoLabel></legend>
    <label v-for="value in CONNECTION_LEVELS" :key="value" :for="`${id}-${value}`" class="flex min-h-11 cursor-pointer items-start gap-3 rounded-lg px-1 py-2 hover:bg-raise-2">
      <input :id="`${id}-${value}`" v-model="level" type="radio" :name="`${id}-level`" :value="value" class="mt-1 size-4 shrink-0 accent-highlight" />
      <span class="flex min-w-0 flex-col">
        <span class="text-sm font-medium">{{ t(`github.levels.${value}`) }}</span>
        <span class="text-[13px] leading-snug text-mute">{{ t(`github.levelHints.${value}`) }}</span>
      </span>
    </label>
    <p v-if="level === 'full'" class="m-0 flex items-start gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="status">
      <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warn" aria-hidden="true" />
      {{ t("github.connect.fullWarning") }}
    </p>
  </fieldset>
</template>
