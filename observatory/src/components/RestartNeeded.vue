<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { TriangleAlert } from "@lucide/vue";

// The mark of a Claude session that must restart to read a change of the configuration of Claude: its
// page (SessionControl) restarts it.
const { t } = useI18n();
</script>

<template>
  <span class="inline-flex text-amber-700 dark:text-amber-400" :title="t('session.restartNeeded')">
    <TriangleAlert class="size-4" aria-hidden="true" />
    <span class="sr-only">{{ t("session.restartNeeded") }}</span>
  </span>
</template>
