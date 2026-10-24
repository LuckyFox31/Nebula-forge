<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { Moon, Sun } from "@lucide/vue";
import NebulaMark from "@/components/brand/NebulaMark.vue";
import NavCountTag from "@/components/shell/NavCountTag.vue";
import NurseryPanel from "@/components/shell/NurseryPanel.vue";
import { SECTIONS, sectionOf } from "@/lib/navigation";
import { useTheme } from "@/lib/theme";
import { useAccountStore } from "@/stores/account";
import { useNavCountsStore } from "@/stores/nav-counts";

// The sidebar of a computer, as the mockup draws it: the logo, every section with its count (the
// current one marked aria-current), the Nursery, then the account of the owner, which opens the page
// Account, and the button that switches between light and dark (Auto is on the page Account). It has no
// place on a phone, where the tab bar and the shared menu take its role.
const { t } = useI18n();
const route = useRoute();
const navCounts = useNavCountsStore();
const account = useAccountStore();
const { state: resolvedTheme, store: theme } = useTheme();
const current = computed(() => sectionOf(route.name));
const dark = computed(() => resolvedTheme.value === "dark");

function switchTheme() {
  theme.value = dark.value ? "light" : "dark";
}
</script>

<template>
  <aside class="sticky top-0 hidden h-dvh w-[248px] shrink-0 flex-col gap-7 overflow-y-auto border-r border-line bg-side px-[18px] py-7 md:flex">
    <RouterLink :to="{ name: 'overview' }" class="flex items-center gap-2.5 rounded-md px-2 no-underline focus-visible:outline-2 focus-visible:outline-highlight">
      <NebulaMark class="size-[34px]" />
      <span class="nebula-text font-display text-[22px] leading-none font-semibold tracking-[-0.01em]">{{ t("app.nebula") }}</span>
      <span class="sr-only">{{ t("app.name") }}</span>
    </RouterLink>

    <nav :aria-label="t('nav.navigation')" class="flex flex-col gap-0.5">
      <RouterLink
        v-for="section in SECTIONS"
        :key="section.route"
        :to="{ name: section.route }"
        :aria-current="current === section.route ? 'page' : undefined"
        class="flex h-10 items-center gap-3 rounded-lg px-3 text-sm leading-none font-medium no-underline transition-colors focus-visible:outline-2 focus-visible:outline-highlight"
        :class="current === section.route ? 'bg-nav-on text-ink' : 'text-mute hover:bg-nav-hover hover:text-ink'"
      >
        <component :is="section.icon" class="size-[18px] shrink-0" stroke-width="1.75" aria-hidden="true" />
        {{ t(section.label) }}
        <NavCountTag v-if="navCounts.counts[section.route]" :count="navCounts.counts[section.route]!" />
      </RouterLink>
    </nav>

    <div class="mt-auto flex flex-col gap-4">
      <NurseryPanel />
      <div class="flex items-center gap-2">
        <RouterLink
          :to="{ name: 'account' }"
          :aria-current="current === 'account' ? 'page' : undefined"
          class="flex min-h-11 min-w-0 flex-1 items-center gap-2.5 rounded-lg px-2 no-underline transition-colors hover:bg-nav-hover focus-visible:outline-2 focus-visible:outline-highlight"
          :class="{ 'bg-nav-on': current === 'account' }"
        >
          <span class="grid size-8 shrink-0 place-items-center rounded-full bg-nav-on font-display text-[13px] font-semibold text-ink" aria-hidden="true">
            {{ account.initial }}
          </span>
          <span class="grid min-w-0 leading-tight">
            <span class="truncate text-[13px] text-mute">{{ account.email ?? t("shell.owner") }}</span>
            <span class="sr-only">{{ t("account.label") }}</span>
          </span>
        </RouterLink>
        <button
          type="button"
          class="grid size-9 shrink-0 place-items-center rounded-md text-mute transition-colors hover:bg-nav-hover hover:text-ink focus-visible:outline-2 focus-visible:outline-highlight"
          :aria-label="dark ? t('shell.themeToLight') : t('shell.themeToDark')"
          @click="switchTheme"
        >
          <Sun v-if="dark" class="size-[18px]" stroke-width="1.75" aria-hidden="true" />
          <Moon v-else class="size-[18px]" stroke-width="1.75" aria-hidden="true" />
        </button>
      </div>
    </div>
  </aside>
</template>
