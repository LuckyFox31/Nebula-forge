<script setup lang="ts">
import { computed, onMounted } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, RouterView, useRoute } from "vue-router";
import { MonoLabel } from "@/components/equinox";
import FadeScroll from "@/components/FadeScroll.vue";
import { restartSessions } from "@/lib/configurations";
import { useMcpStore } from "@/stores/mcp";
import { usePluginsStore } from "@/stores/plugins";
import { useProtosStore } from "@/stores/protos";
import { useSkillsStore } from "@/stores/skills";
import { useSkyStore } from "@/stores/sky";

// The Configurations of Claude on Nebula (ADR 0021, spec #195, mockup Config): what every session gets,
// the Nursery and the Pulsars included. The headline counts the global Skills, MCP servers and plugins;
// the band under it says what a change reaches (the Nursery, the Protos and those created later, the
// Pulsars, which run unattended) and how many sessions still wait for a restart. One tab per kind, each
// with its own address and its count.
const { t } = useI18n();
const route = useRoute();
const skills = useSkillsStore();
const mcp = useMcpStore();
const plugins = usePluginsStore();
const protos = useProtosStore();
const sky = useSkyStore();

const skillCount = computed(() => skills.skills(null)?.length ?? null);
const serverCount = computed(() => mcp.config(null)?.servers.length ?? null);
const pluginCount = computed(() => plugins.config(null)?.plugins.length ?? null);
const known = computed(() => skillCount.value !== null && serverCount.value !== null && pluginCount.value !== null);

const protoCount = computed(() => protos.protos?.length ?? 0);
const pulsarCount = computed(() => sky.pulsars?.pulsars.length ?? null);
const toRestart = computed(() => restartSessions(protos.protos ?? [], protos.nursery).length);

const tabs = computed(() => [
  { route: "configurations-skills", label: t("configurations.tabs.skills"), count: skillCount.value },
  { route: "configurations-claude", label: t("configurations.tabs.claude"), count: null },
  {
    route: "configurations-mcp",
    label: t("configurations.tabs.mcp"),
    count: serverCount.value === null || pluginCount.value === null ? null : serverCount.value + pluginCount.value,
  },
]);

// The panel of the open tab reads its own level; the counts of the others are read once here.
onMounted(() => {
  skills.ensure(null);
  mcp.ensure(null);
  plugins.ensure(null);
});
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-6 md:gap-7">
    <header class="flex flex-col gap-4.5">
      <div class="flex max-w-[820px] flex-col gap-3">
        <MonoLabel>{{ t("configurations.eyebrow") }}</MonoLabel>
        <h1 class="m-0 font-display text-[38px] leading-none font-semibold tracking-[-0.035em] md:text-[56px]">
          <template v-if="known">
            {{ t("configurations.headlineSkills", { n: skillCount }, skillCount!) }}
            {{ t("configurations.headlineServers", { n: serverCount }, serverCount!) }}
            <span class="text-highlight">{{ t("configurations.headlinePlugins", { n: pluginCount }, pluginCount!) }}</span>
          </template>
          <template v-else>{{ t("configurations.title") }}</template>
        </h1>
        <p class="m-0 text-[15px] leading-normal text-mute">{{ t("configurations.description") }}</p>
      </div>

      <!-- What a global change reaches: every session, those created later, the Pulsars unattended. -->
      <div class="flex flex-wrap items-center gap-x-5 gap-y-2.5 rounded-[14px] bg-highlight-soft px-4 py-3.5 shadow-[inset_0_0_0_1px_var(--line)]">
        <MonoLabel class="text-highlight">{{ t("configurations.reaches") }}</MonoLabel>
        <span class="inline-flex items-center gap-2 text-sm"><span class="size-2 bg-highlight" aria-hidden="true" />{{ t("configurations.reachNursery") }}</span>
        <span class="inline-flex items-center gap-2 text-sm"><span class="size-2 bg-highlight" aria-hidden="true" />{{ t("configurations.reachProtos", { n: protoCount }, protoCount) }}</span>
        <span v-if="pulsarCount !== null" class="inline-flex items-center gap-2 text-sm">
          <span class="size-2 bg-warn" aria-hidden="true" />{{ t("configurations.reachPulsars", { n: pulsarCount }, pulsarCount) }}
        </span>
        <RouterLink
          v-if="toRestart > 0"
          :to="{ name: 'configurations-claude' }"
          class="text-[13px] font-medium text-warn md:ml-auto"
        >
          {{ t("configurations.reachToRestart", { n: toRestart }, toRestart) }}
        </RouterLink>
        <span v-else class="hidden text-[13px] text-faint md:ml-auto md:inline">{{ t("configurations.reachRestart") }}</span>
      </div>

      <nav class="border-b border-line" :aria-label="t('configurations.tabs.label')">
        <FadeScroll axis="x">
          <div class="flex gap-0.5">
            <RouterLink
              v-for="tab in tabs"
              :key="tab.route"
              :to="{ name: tab.route }"
              class="-mb-px inline-flex h-11.5 shrink-0 items-center gap-2 border-b-2 px-3 text-sm font-medium whitespace-nowrap no-underline transition-colors outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-highlight"
              :class="route.name === tab.route ? 'border-highlight text-ink' : 'border-transparent text-mute hover:text-ink'"
              :aria-current="route.name === tab.route ? 'page' : undefined"
            >
              {{ tab.label }}
              <template v-if="tab.count !== null">
                <span class="font-mono text-[11px] leading-none font-medium text-faint tabular-nums" aria-hidden="true">{{ tab.count }}</span>
                <span class="sr-only">({{ tab.count }})</span>
              </template>
            </RouterLink>
          </div>
        </FadeScroll>
      </nav>
    </header>

    <RouterView v-slot="{ Component }">
      <Transition name="page" mode="out-in">
        <component :is="Component" :key="String(route.name)" />
      </Transition>
    </RouterView>
  </div>
</template>
