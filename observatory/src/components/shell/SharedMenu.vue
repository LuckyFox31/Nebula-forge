<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import NavCountTag from "@/components/shell/NavCountTag.vue";
import ThemeSegments from "@/components/shell/ThemeSegments.vue";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { SECTIONS, sectionOf } from "@/lib/navigation";
import { useAccountStore } from "@/stores/account";
import { useNavCountsStore } from "@/stores/nav-counts";

// The shared menu of the phone, opened by More in the tab bar: every section with its count, two by two,
// the current one outlined and marked aria-current, then the account of the owner, which opens the page
// Account, and the theme (Light, Dark, Auto). It closes as soon as a page is chosen.
const open = defineModel<boolean>("open", { default: false });
const { t } = useI18n();
const route = useRoute();
const navCounts = useNavCountsStore();
const account = useAccountStore();
const current = computed(() => sectionOf(route.name));
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent side="bottom" class="max-h-[90dvh] gap-3.5 overflow-y-auto rounded-t-[28px] border-0 px-4 pt-2.5 pb-[calc(env(safe-area-inset-bottom)+1.5rem)]">
      <span class="h-[5px] w-10 self-center rounded-full bg-line" aria-hidden="true" />
      <SheetTitle class="sr-only">{{ t("shell.menu") }}</SheetTitle>
      <SheetDescription class="sr-only">{{ t("shell.menuDescription") }}</SheetDescription>
      <nav :aria-label="t('nav.navigation')" class="mt-8 grid grid-cols-2 gap-2">
        <RouterLink
          v-for="section in SECTIONS"
          :key="section.route"
          :to="{ name: section.route }"
          :aria-current="current === section.route ? 'page' : undefined"
          class="flex min-h-14 min-w-0 items-center gap-3 rounded-[14px] bg-raise-2 px-3 text-sm leading-none font-medium text-ink no-underline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-highlight"
          :class="{ 'shadow-[inset_0_0_0_2px_var(--highlight)]': current === section.route }"
          @click="open = false"
        >
          <component :is="section.icon" class="size-5 shrink-0" stroke-width="1.75" aria-hidden="true" />
          <span class="min-w-0 truncate">{{ t(section.label) }}</span>
          <NavCountTag v-if="navCounts.counts[section.route]" :count="navCounts.counts[section.route]!" />
        </RouterLink>
      </nav>
      <div class="flex flex-wrap items-center gap-2.5">
        <RouterLink
          :to="{ name: 'account' }"
          :aria-current="current === 'account' ? 'page' : undefined"
          class="flex min-h-11 min-w-0 flex-1 items-center gap-2.5 rounded-lg no-underline focus-visible:outline-2 focus-visible:outline-highlight"
          @click="open = false"
        >
          <span class="grid size-9 shrink-0 place-items-center rounded-full bg-raise-2 font-display text-[13px] font-semibold text-ink" aria-hidden="true">
            {{ account.initial }}
          </span>
          <span class="grid min-w-0 leading-tight">
            <span class="truncate text-sm text-ink">{{ account.email ?? t("shell.owner") }}</span>
            <span class="text-xs text-mute">{{ t("account.label") }}</span>
          </span>
        </RouterLink>
        <ThemeSegments class="ml-auto" />
      </div>
    </SheetContent>
  </Sheet>
</template>
