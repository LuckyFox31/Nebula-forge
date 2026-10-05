<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, RouterView, useRoute } from "vue-router";
import type { Proto } from "../../../shared/protos";
import { ICONS } from "@/lib/icons";

// The Configurations of Claude on a Proto (ADR 0021): what its session gets beyond the global ones,
// in its repository. One tab per kind, each with its own address, as on the page Configurations.
defineProps<{ proto: Proto }>();

const { t } = useI18n();
const route = useRoute();

const tabs = computed(() => [
  { route: "proto-configurations-skills", label: t("configurations.tabs.skills"), icon: ICONS.skill },
  { route: "proto-configurations-claude", label: t("configurations.tabs.claude"), icon: ICONS.session },
  { route: "proto-configurations-mcp", label: t("configurations.tabs.mcp"), icon: ICONS.mcp },
]);
</script>

<template>
  <div class="grid gap-4">
    <nav class="flex gap-1 overflow-x-auto" :aria-label="t('configurations.tabs.label')">
      <RouterLink
        v-for="tab in tabs"
        :key="tab.route"
        :to="{ name: tab.route, params: { name: proto.name } }"
        class="flex shrink-0 items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors"
        :class="route.name === tab.route ? 'bg-muted text-foreground' : 'text-muted-foreground hover:text-foreground'"
        :aria-current="route.name === tab.route ? 'page' : undefined"
      >
        <component :is="tab.icon" class="size-4" aria-hidden="true" />
        {{ tab.label }}
      </RouterLink>
    </nav>
    <RouterView v-slot="{ Component }">
      <component :is="Component" :proto="proto" />
    </RouterView>
  </div>
</template>
