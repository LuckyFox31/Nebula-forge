<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, RouterView, useRoute } from "vue-router";
import type { Proto } from "../../../shared/protos";

// The Configurations of Claude on a Proto (ADR 0021, spec #195, mockup Proto-skills, -claude and -mcp):
// what its session gets beyond the global ones, in its repository. Three kinds in segments (Skills, Claude,
// MCP & Plugins), each with its own address, and the reminder that Nebula writes them into the repository
// without ever committing them; each kind is drawn as on the page Configurations.
defineProps<{ proto: Proto }>();

const { t } = useI18n();
const route = useRoute();

const tabs = computed(() => [
  { route: "proto-configurations-skills", label: t("configurations.tabs.skills") },
  { route: "proto-configurations-claude", label: t("configurations.tabs.claude") },
  { route: "proto-configurations-mcp", label: t("configurations.tabs.mcp") },
]);
</script>

<template>
  <div class="flex flex-col gap-5">
    <div class="flex flex-wrap items-center gap-3">
      <nav class="flex flex-wrap gap-1" :aria-label="t('configurations.tabs.label')">
        <RouterLink
          v-for="tab in tabs"
          :key="tab.route"
          :to="{ name: tab.route, params: { name: proto.name } }"
          class="inline-flex h-11 items-center rounded-full px-3.5 text-[13px] font-medium no-underline transition-colors outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-highlight sm:h-9"
          :class="route.name === tab.route ? 'bg-strong text-on-strong' : 'text-mute shadow-[inset_0_0_0_1px_var(--line)] hover:text-ink'"
          :aria-current="route.name === tab.route ? 'page' : undefined"
        >
          {{ tab.label }}
        </RouterLink>
      </nav>
      <span class="text-[13px] text-mute sm:ml-auto">{{ t("configurations.protoNote") }}</span>
    </div>
    <RouterView v-slot="{ Component }">
      <component :is="Component" :proto="proto" />
    </RouterView>
  </div>
</template>
