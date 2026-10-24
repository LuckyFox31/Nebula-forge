<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { Menu } from "@lucide/vue";
import { PHONE_TABS, SECTIONS, sectionOf } from "@/lib/navigation";
import { useNavCountsStore } from "@/stores/nav-counts";

// The tab bar of the phone, fixed at the bottom of every page, as the mockup docks it: the tabs of
// PHONE_TABS (Overview, Protos; the Inbox comes with #200), each 56 px high, the current one marked by
// the highlight and aria-current, an alert count (warn or bad) as a badge; then More, which opens the
// shared menu, and stands for the current page when it is none of the tabs.
const more = defineModel<boolean>("more", { default: false });
const { t } = useI18n();
const route = useRoute();
const navCounts = useNavCountsStore();
const tabs = computed(() => PHONE_TABS.map((tab) => SECTIONS.find((section) => section.route === tab)!));
const current = computed(() => sectionOf(route.name));
const onMore = computed(() => current.value !== null && !(PHONE_TABS as string[]).includes(current.value));
</script>

<template>
  <nav
    :aria-label="t('shell.tabs')"
    class="fixed inset-x-0 bottom-0 z-40 grid bg-raise px-2 pt-1.5 pb-[calc(env(safe-area-inset-bottom)+0.5rem)] shadow-[0_-1px_0_var(--line)] md:hidden"
    :style="{ gridTemplateColumns: `repeat(${tabs.length + 1}, minmax(0, 1fr))` }"
  >
    <RouterLink
      v-for="tab in tabs"
      :key="tab.route"
      :to="{ name: tab.route }"
      :aria-current="current === tab.route ? 'page' : undefined"
      class="relative flex min-h-14 flex-col items-center justify-center gap-[5px] text-[11px] leading-none font-medium no-underline focus-visible:outline-2 focus-visible:outline-highlight"
      :class="current === tab.route ? 'text-ink' : 'text-faint'"
    >
      <span v-if="current === tab.route" class="absolute top-0 h-[3px] w-5 bg-highlight" aria-hidden="true" />
      <component :is="tab.icon" class="size-[22px]" stroke-width="1.75" aria-hidden="true" />
      {{ t(tab.label) }}
      <span
        v-if="navCounts.alerts(navCounts.counts[tab.route])"
        class="absolute top-1.5 left-[calc(50%+6px)] h-4 min-w-4 rounded-full px-1 text-center text-[10px] leading-4 font-semibold"
        :class="navCounts.counts[tab.route]!.tone === 'bad' ? 'bg-bad text-on-bad' : 'bg-warn text-on-warn'"
      >
        <span aria-hidden="true">{{ navCounts.counts[tab.route]!.value }}</span>
        <span class="sr-only">{{ navCounts.counts[tab.route]!.label ?? navCounts.counts[tab.route]!.value }}</span>
      </span>
    </RouterLink>
    <button
      type="button"
      class="relative flex min-h-14 flex-col items-center justify-center gap-[5px] text-[11px] leading-none font-medium focus-visible:outline-2 focus-visible:outline-highlight"
      :class="onMore || more ? 'text-ink' : 'text-faint'"
      aria-haspopup="dialog"
      :aria-expanded="more"
      @click="more = true"
    >
      <span v-if="onMore" class="absolute top-0 h-[3px] w-5 bg-highlight" aria-hidden="true" />
      <Menu class="size-[22px]" stroke-width="1.75" aria-hidden="true" />
      {{ t("nav.more") }}
    </button>
  </nav>
</template>
