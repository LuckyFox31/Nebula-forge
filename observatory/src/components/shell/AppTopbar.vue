<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { Search } from "@lucide/vue";
import AccountMenu from "@/components/shell/AccountMenu.vue";
import AppBreadcrumb from "@/components/shell/AppBreadcrumb.vue";
import LanguageMenu from "@/components/shell/LanguageMenu.vue";
import ThemeMenu from "@/components/shell/ThemeMenu.vue";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { SidebarTrigger } from "@/components/ui/sidebar";

defineEmits<{ search: [] }>();
const { t } = useI18n();
const mac = /Mac|iPhone|iPad/.test(navigator.platform);
</script>

<template>
  <header
    class="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-3 backdrop-blur supports-[backdrop-filter]:bg-background/65 sm:px-4"
  >
    <SidebarTrigger :label="t('nav.toggleSidebar')" class="-ml-1" />
    <Separator orientation="vertical" class="mr-1 data-[orientation=vertical]:h-4" />
    <AppBreadcrumb />
    <div class="ml-auto flex items-center gap-1">
      <Button variant="outline" size="sm" class="hidden w-64 justify-start gap-2 text-muted-foreground md:inline-flex lg:w-80" @click="$emit('search')">
        <Search />
        <span class="truncate">{{ t("palette.open") }}</span>
        <kbd class="ml-auto inline-flex h-5 items-center gap-0.5 rounded border bg-muted px-1.5 font-mono text-[10px] leading-none font-medium">{{ mac ? "⌘" : "Ctrl" }} K</kbd>
      </Button>
      <Button variant="ghost" size="icon" class="md:hidden" :aria-label="t('palette.open')" @click="$emit('search')">
        <Search />
      </Button>
      <LanguageMenu />
      <ThemeMenu />
      <AccountMenu />
    </div>
  </header>
</template>
