<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { RouterView } from "vue-router";
import { MotionConfig } from "motion-v";
import AppSidebar from "@/components/shell/AppSidebar.vue";
import AppTopbar from "@/components/shell/AppTopbar.vue";
import CommandPalette from "@/components/shell/CommandPalette.vue";
import ConnectionNotice from "@/components/shell/ConnectionNotice.vue";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { useProtosStore } from "@/stores/protos";

// The frame of every page but the login one: the sidebar, the top bar, the command palette, and the
// page itself over the whole width. The Protos are listened to here: the sidebar shows them.
const protos = useProtosStore();
const palette = ref(false);

onMounted(() => protos.listen());
onUnmounted(() => protos.stop());
</script>

<template>
  <MotionConfig reduced-motion="user">
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset class="relative min-w-0 overflow-x-clip">
        <div class="nebula-glow pointer-events-none absolute inset-x-0 top-0 h-80" aria-hidden="true" />
        <AppTopbar @search="palette = true" />
        <ConnectionNotice />
        <main id="content" class="relative flex-1 px-4 py-4 sm:px-6 lg:px-8">
          <RouterView v-slot="{ Component, route }">
            <Transition name="page" mode="out-in">
              <component :is="Component" :key="route.matched[0]?.path" />
            </Transition>
          </RouterView>
        </main>
      </SidebarInset>
      <CommandPalette v-model:open="palette" />
    </SidebarProvider>
  </MotionConfig>
</template>
