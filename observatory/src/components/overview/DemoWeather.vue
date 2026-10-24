<script setup lang="ts">
import { onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { demoWeather } from "@/lib/demo-weather";
import { SKY_STATES, type SkyState } from "@/lib/sky";
import { useSkyStore } from "@/stores/sky";

// The switch of the weather, in the demo mode only (spec #195): the overview loads it under the
// development server of Vite alone (import.meta.env.DEV), so it is never part of the build Nebula serves.
// Each state changes the snapshot of the sky (lib/demo-weather.ts): the headline, the Inbox and the lists
// of the overview agree with it. Live gives the demo back as it is; leaving the overview does too.
const { t } = useI18n();
const sky = useSkyStore();
const chosen = ref<"live" | SkyState>("live");

function choose(value: unknown) {
  if (typeof value !== "string") return;
  chosen.value = value as "live" | SkyState;
  const state = (SKY_STATES as readonly string[]).includes(value) ? (value as SkyState) : null;
  sky.override = state ? (snapshot) => demoWeather(snapshot, state) : null;
}

onUnmounted(() => (sky.override = null));
</script>

<template>
  <section class="flex flex-col gap-2 rounded-xl border border-dashed border-line p-3" :aria-label="t('overview.demo.label')">
    <p class="eq-label m-0">{{ t("overview.demo.label") }} · <span class="normal-case tracking-normal">{{ t("overview.demo.hint") }}</span></p>
    <ToggleGroup type="single" :model-value="chosen" class="flex-wrap justify-start" @update:model-value="choose">
      <ToggleGroupItem value="live" class="h-9">{{ t("overview.demo.live") }}</ToggleGroupItem>
      <ToggleGroupItem v-for="state in SKY_STATES" :key="state" :value="state" class="h-9">{{ t(`headline.states.${state}`) }}</ToggleGroupItem>
    </ToggleGroup>
  </section>
</template>
