<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { Search } from "@lucide/vue";
import NebulaMark from "@/components/brand/NebulaMark.vue";
import NewProtoDialog from "@/components/overview/NewProtoDialog.vue";
import PageCrumbs from "@/components/shell/PageCrumbs.vue";
import { Button } from "@/components/ui/button";

// The head of every page, in place of the former top bar: on a computer, where the page is, then the
// search ("Search or run a command", ⌘K, the command palette) and New Proto; on a phone, the logo, then
// the same two as icon buttons of 44 px, the navigation being the tab bar at the bottom.
defineEmits<{ search: [] }>();
const { t } = useI18n();
const mac = /Mac|iPhone|iPad/.test(navigator.platform);
</script>

<template>
  <header class="flex flex-wrap items-center gap-3">
    <RouterLink :to="{ name: 'overview' }" class="flex h-12 items-center gap-2.5 rounded-md no-underline focus-visible:outline-2 focus-visible:outline-highlight md:hidden">
      <NebulaMark class="size-8" />
      <span class="nebula-text font-display text-xl leading-none font-semibold">{{ t("app.nebula") }}</span>
      <span class="sr-only">{{ t("nav.overview") }}</span>
    </RouterLink>
    <div class="hidden min-w-0 flex-1 md:block">
      <PageCrumbs />
    </div>
    <div class="ml-auto flex items-center gap-2.5">
      <Button variant="outline" class="hidden min-w-[220px] justify-start text-mute md:inline-flex" @click="$emit('search')">
        <Search aria-hidden="true" />
        {{ t("shell.search") }}
        <kbd class="ml-auto pl-3 font-mono text-[11px] leading-none font-medium" :aria-label="mac ? 'Command K' : 'Control K'">{{ mac ? "⌘K" : "Ctrl K" }}</kbd>
      </Button>
      <Button variant="ghost" size="icon-lg" class="md:hidden" :aria-label="t('shell.search')" @click="$emit('search')">
        <Search class="size-5" aria-hidden="true" />
      </Button>
      <NewProtoDialog size="default" compact-on-phone />
    </div>
  </header>
</template>
