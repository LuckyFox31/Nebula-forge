<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterView } from "vue-router";
import { MotionConfig } from "motion-v";
import AppSidebar from "@/components/shell/AppSidebar.vue";
import CommandPalette from "@/components/shell/CommandPalette.vue";
import ConnectionNotice from "@/components/shell/ConnectionNotice.vue";
import PageTop from "@/components/shell/PageTop.vue";
import PhoneTabBar from "@/components/shell/PhoneTabBar.vue";
import SharedMenu from "@/components/shell/SharedMenu.vue";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useShellCounts } from "@/lib/shell-counts";
import { useAccountStore } from "@/stores/account";
import { useProtosStore } from "@/stores/protos";

// The frame of every page but the login one and the full-screen ones (Equinox, spec #195): on a computer
// the sidebar, on a phone the tab bar at the bottom and its shared menu; on both the head of the page
// (search and New Proto), the notice of a lost connection, the page, and the command palette. The Protos
// are listened to here: the sidebar, the counts and the Nursery show them live.
//
// To plug into the frame: a count next to a section comes from useNavCountsStore().provide (see
// stores/nav-counts.ts); a tab of the phone from PHONE_TABS (lib/navigation.ts); a text after the path
// of the page from usePageContext (lib/page-context.ts). Every tooltip of a page takes its provider from here.
const { t } = useI18n();
const protos = useProtosStore();
const account = useAccountStore();
const palette = ref(false);
const menu = ref(false);
useShellCounts();

onMounted(() => {
  protos.listen();
  void account.load();
});
onUnmounted(() => protos.stop());
</script>

<template>
  <MotionConfig reduced-motion="user">
    <TooltipProvider>
      <a
        href="#content"
        class="sr-only z-50 rounded-lg bg-strong px-4 py-2 text-on-strong focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >{{ t("app.skipToContent") }}</a>
      <div class="flex min-h-dvh bg-bg">
        <AppSidebar />
        <div class="flex min-w-0 flex-1 flex-col overflow-x-clip">
          <ConnectionNotice />
          <div class="flex flex-1 flex-col gap-6 px-4 pt-4 pb-[calc(env(safe-area-inset-bottom)+6.5rem)] md:gap-8 md:px-8 md:pt-7 md:pb-14 xl:px-12">
            <PageTop @search="palette = true" />
            <main id="content" tabindex="-1" class="relative flex-1 outline-none">
              <RouterView v-slot="{ Component, route }">
                <Transition name="page" mode="out-in">
                  <component :is="Component" :key="route.matched[0]?.path" />
                </Transition>
              </RouterView>
            </main>
          </div>
        </div>
      </div>
      <PhoneTabBar v-model:more="menu" />
      <SharedMenu v-model:open="menu" />
      <CommandPalette v-model:open="palette" />
    </TooltipProvider>
  </MotionConfig>
</template>
