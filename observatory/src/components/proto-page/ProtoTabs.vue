<script setup lang="ts">
import { computed, onMounted, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import type { Proto } from "../../../shared/protos";
import FadeScroll from "@/components/FadeScroll.vue";
import { PROTO_TABS, protoTabCounts, tabOf } from "@/lib/proto-tabs";
import { useEnvStore } from "@/stores/env";
import { useGuestsStore } from "@/stores/guests";
import { useProtoCountsStore } from "@/stores/proto-counts";
import { useSkyStore } from "@/stores/sky";

// The tabs of a Proto (spec #195, mockup Proto): underlined, each with its count in faint mono, in a
// row that scrolls sideways on a phone. Each tab has its own address; the logs of a service stay in
// Services, a Pulsar in Pulsars, Skills, Claude and MCP in Configurations (lib/proto-tabs.ts).
//
// The counts come from the stores that already know them (the Proto itself, the Pulsars and the Guests
// of the sky), and, read when the Proto opens, its volumes and Charts (stores/proto-counts.ts) and its
// .env (stores/env.ts). A count still unknown shows nothing.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const route = useRoute();
const sky = useSkyStore();
const guests = useGuestsStore();
const env = useEnvStore();
const counts = useProtoCountsStore();

const current = computed(() => tabOf(route.name as string | undefined));
const values = computed(() =>
  protoTabCounts({
    proto: props.proto,
    pulsars: sky.pulsars?.pulsars ?? null,
    guests: guests.view?.guests ?? null,
    variables: env.env(props.proto.name)?.variables.length ?? null,
    volumes: counts.volumes,
    charts: counts.charts[props.proto.name] ?? null,
    now: sky.now,
  }),
);

function load(name: string) {
  void counts.load(name);
  // The Variables tab reads its .env on its own: only once here.
  if (env.env(name) === null) void env.load(name);
}

onMounted(() => load(props.proto.name));
watch(
  () => props.proto.name,
  (name) => load(name),
);
</script>

<template>
  <nav class="border-b border-line" :aria-label="t('proto.tabs.label')">
    <FadeScroll axis="x">
      <div class="flex gap-0.5">
        <RouterLink
          v-for="tab in PROTO_TABS"
          :key="tab.id"
          :to="{ name: tab.route, params: { name: proto.name } }"
          class="-mb-px inline-flex h-11.5 shrink-0 items-center gap-2 border-b-2 px-3 text-sm font-medium whitespace-nowrap no-underline transition-colors outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-highlight"
          :class="current === tab.id ? 'border-highlight text-ink' : 'border-transparent text-mute hover:text-ink'"
          :aria-current="current === tab.id ? 'page' : undefined"
        >
          {{ t(`proto.tabs.${tab.id}`) }}
          <template v-if="values[tab.id] !== null">
            <span class="font-mono text-[11px] leading-none font-medium text-faint tabular-nums" aria-hidden="true">{{ values[tab.id] }}</span>
            <span class="sr-only">({{ values[tab.id] }})</span>
          </template>
        </RouterLink>
      </div>
    </FadeScroll>
  </nav>
</template>
