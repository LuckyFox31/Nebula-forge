<script setup lang="ts">
import { computed, onMounted, onUnmounted } from "vue";
import { useI18n } from "vue-i18n";
import { RouterView, useRoute } from "vue-router";
import ProtoHeader from "@/components/proto-page/ProtoHeader.vue";
import { Skeleton } from "@/components/ui/skeleton";
import { tabOf } from "@/lib/proto-tabs";
import { useCurrentProto } from "@/lib/proto";
import { useProtosStore } from "@/stores/protos";

// A Proto (spec #195, mockup Proto): its head (components/proto-page/ProtoHeader.vue: state, session,
// services, isolation, actions, Previews, "Open code", GitHub, and the tabs with their counts), then the
// panel of its tab, each tab with its own address. Each tab (pages/proto/Proto*Tab.vue) gets the Proto as
// its prop and lays itself out with components/proto-page (TabColumns, TabSection, SideCard). On a phone,
// everything stacks: the head, its actions, the tabs that scroll sideways, the panel.
const { t } = useI18n();
const route = useRoute();
const protos = useProtosStore();
const { name, proto } = useCurrentProto();
// The tab of the route: the logs of a service and a Pulsar are in theirs, so moving between them keeps the panel.
const tabKey = computed(() => tabOf(route.name as string | undefined) ?? String(route.name));

onMounted(() => protos.listen());
onUnmounted(() => protos.stop());
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-7 pb-8 max-md:gap-5">
    <p v-if="protos.error" class="text-sm text-bad" role="alert">{{ protos.error }}</p>
    <div v-if="protos.protos === null" class="grid gap-3">
      <Skeleton class="h-14 w-72" />
      <Skeleton class="h-10 w-full" />
      <Skeleton class="h-72 w-full" />
    </div>
    <div v-else-if="!proto" class="flex flex-col gap-2 rounded-card px-5 py-6 shadow-[inset_0_0_0_1px_var(--line)]">
      <h1 class="m-0 font-display text-2xl font-semibold">{{ t("protos.notFound", { name }) }}</h1>
      <p class="m-0 text-sm text-mute">{{ t("protos.notFoundHint") }}</p>
    </div>

    <template v-else>
      <ProtoHeader :proto="proto" />
      <div class="min-w-0">
        <RouterView v-slot="{ Component }">
          <Transition name="page" mode="out-in">
            <component :is="Component" :key="tabKey" :proto="proto" />
          </Transition>
        </RouterView>
      </div>
    </template>
  </div>
</template>
