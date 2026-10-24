<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted } from "vue";
import InboxExcerpt from "@/components/inbox/InboxExcerpt.vue";
import NurseryCard from "@/components/overview/NurseryCard.vue";
import OverviewProtos from "@/components/overview/OverviewProtos.vue";
import OverviewPulsars from "@/components/overview/OverviewPulsars.vue";
import RecentActivity from "@/components/overview/RecentActivity.vue";
import SkyBand from "@/components/overview/SkyBand.vue";
import SkyHeadline from "@/components/overview/SkyHeadline.vue";
import { currentLocale } from "@/i18n";
import { formatClock } from "@/lib/format";
import { usePageContext } from "@/lib/page-context";
import { useProtosStore } from "@/stores/protos";
import { useSkyStore } from "@/stores/sky";

// The overview of Nebula, after the mockup Equinox (spec #195): the headline and its key figures, the
// band of the sky (the metrics of the server; their 12 hours come with #202), then the numbered
// sections: the Inbox, the Protos, the Pulsars and the last Activity, and the Nursery at the foot.
//
// Everything reads the sky (stores/sky.ts), which the shell keeps live: the headline follows each
// sample, and the lists draw from the same snapshot as the headline, so the page never contradicts it
// (in the demo mode, the switch of the weather changes that snapshot).
const protos = useProtosStore();
const sky = useSkyStore();

/** The switch of the weather of the demo mode: loaded under the development server only, never built. */
const DemoWeather = import.meta.env.DEV ? defineAsyncComponent(() => import("@/components/overview/DemoWeather.vue")) : null;

// The head of the page: "Overview · Friday 23 October · 21:42", on a computer.
usePageContext(() => {
  const date = new Date(sky.now).toLocaleDateString(currentLocale(), { weekday: "long", day: "numeric", month: "long" });
  return `${date} · ${formatClock(sky.now)}`;
});

const snapshot = computed(() => sky.snapshot);

onMounted(() => protos.listen());
onUnmounted(() => protos.stop());
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-7 pb-6 md:gap-12">
    <SkyHeadline />
    <component :is="DemoWeather" v-if="DemoWeather" />
    <SkyBand class="max-md:order-2" :sample="snapshot.sample" />
    <InboxExcerpt class="max-md:order-1" :index="1" />
    <OverviewProtos class="max-md:order-3" :index="2" :protos="snapshot.protos" :error="protos.error" />
    <div class="grid grid-cols-1 gap-7 *:min-w-0 max-md:order-4 md:gap-12 xl:grid-cols-2 xl:gap-14">
      <OverviewPulsars :index="3" :pulsars="snapshot.pulsars" :error="sky.pulsarsError" :now="sky.now" />
      <RecentActivity :index="4" />
    </div>
    <NurseryCard class="max-md:order-5" :index="5" />
  </div>
</template>
