<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, RouterView, useRoute } from "vue-router";
import { ICONS } from "@/lib/icons";

// The Configurations of Claude on Nebula (ADR 0021): what every session gets, the Nursery and the
// Pulsars included. One tab per kind, each with its own address.
const { t } = useI18n();
const route = useRoute();

const tabs = computed(() => [
  { route: "configurations-skills", label: t("configurations.tabs.skills"), icon: ICONS.skill },
  { route: "configurations-claude", label: t("configurations.tabs.claude"), icon: ICONS.session },
  { route: "configurations-mcp", label: t("configurations.tabs.mcp"), icon: ICONS.mcp },
]);
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-4">
    <div class="grid max-w-3xl gap-0.5">
      <h1 class="text-2xl font-semibold tracking-tight">{{ t("configurations.title") }}</h1>
      <p class="text-sm text-muted-foreground">{{ t("configurations.description") }}</p>
    </div>
    <div class="border-b">
      <nav class="-mb-px flex gap-1 overflow-x-auto" :aria-label="t('configurations.tabs.label')">
        <RouterLink
          v-for="tab in tabs"
          :key="tab.route"
          :to="{ name: tab.route }"
          class="flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium transition-colors"
          :class="route.name === tab.route ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'"
          :aria-current="route.name === tab.route ? 'page' : undefined"
        >
          <component :is="tab.icon" class="size-4" aria-hidden="true" />
          {{ tab.label }}
        </RouterLink>
      </nav>
    </div>
    <RouterView v-slot="{ Component }">
      <Transition name="page" mode="out-in">
        <component :is="Component" :key="String(route.name)" />
      </Transition>
    </RouterView>
  </div>
</template>
