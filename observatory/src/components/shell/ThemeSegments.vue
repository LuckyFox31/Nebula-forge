<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { THEMES, type Theme, useTheme } from "@/lib/theme";

// The theme in three segments, Light, Dark and Auto (that of the Device), on the page Account and in the
// shared menu of the phone, each 44 px high: kept on the Device, applied before the first paint by
// public/theme.js.
const { t } = useI18n();
const { store: theme } = useTheme();

function choose(value: unknown) {
  // A segment pressed again stays on: a theme is always chosen.
  if (typeof value === "string" && (THEMES as readonly string[]).includes(value)) theme.value = value as Theme;
}
</script>

<template>
  <ToggleGroup type="single" :model-value="theme" size="lg" :aria-label="t('theme.label')" @update:model-value="choose">
    <ToggleGroupItem v-for="choice in THEMES" :key="choice" :value="choice" class="h-11 min-w-11">
      {{ t(`theme.${choice}`) }}
    </ToggleGroupItem>
  </ToggleGroup>
</template>
