<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, type RouteLocationRaw } from "vue-router";
import { toast } from "vue-sonner";
import { ArrowRight } from "@lucide/vue";
import { ALL_PULSARS } from "../../../shared/activity";
import { isActive } from "../../../shared/guests";
import NewProtoDialog from "@/components/overview/NewProtoDialog.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatBytes, formatClock, formatList, formatNumber, formatPercent, formatRelative, formatSpan } from "@/lib/format";
import { type MetricFact, nextPulse, type SkyState } from "@/lib/sky";
import { useActionsStore } from "@/stores/actions";
import { useProtosStore } from "@/stores/protos";
import { useSkyStore } from "@/stores/sky";

// The headline of the overview (spec #195, #201): in one word the weather of Nebula, then the single
// fact that matters most, what it means, and the main action, sometimes a second one. The state and its
// facts come from the sky (lib/sky.ts, through stores/sky.ts), which follows each sample and each change
// of the Protos, the Pulsars and the Guests: the headline updates itself, never reloaded.
//
// Beside it on a computer (under it on a phone, in one line), the key figures: the Protos that run, the
// Claude sessions live, the next Pulse, the Guests who have an access; then how long the server has been
// running and when the last sample was taken, so that stale data is never taken for the state of Nebula.
const { t } = useI18n();
const sky = useSkyStore();
const protosStore = useProtosStore();
const actions = useActionsStore();

const headline = computed(() => sky.headline);
const snapshot = computed(() => sky.snapshot);
const now = computed(() => sky.now);
const sample = computed(() => snapshot.value.sample);
const protos = computed(() => snapshot.value.protos ?? []);

/** The colour of the state: of its square, its word and the fact of the phrase. */
const TONES: Record<SkyState, string> = {
  "signal-lost": "text-faint",
  storm: "text-bad",
  turbulence: "text-bad",
  heavy: "text-warn",
  calm: "text-highlight",
  "on-hold": "text-faint",
  dawn: "text-highlight",
  night: "text-faint",
  clear: "text-ok",
};
const tone = computed(() => (headline.value ? TONES[headline.value.state] : "text-faint"));

// The key figures.
const running = computed(() => protos.value.filter((proto) => proto.status !== "stopped").length);
const sessions = computed(
  () => protos.value.filter((proto) => proto.session === "active").length + (protosStore.nursery?.session === "active" ? 1 : 0),
);
const next = computed(() => nextPulse(snapshot.value.pulsars));
const guests = computed(() => snapshot.value.guests?.filter((guest) => isActive(guest, now.value)).length ?? null);
/** How long the server has been running now: its uptime at the last sample, plus the time since. */
const uptime = computed(() => {
  const last = sample.value;
  if (!last || last.uptime === null) return null;
  return last.uptime + Math.max(0, now.value - last.at) / 1000;
});

/** The time of the last sample, then how long the server has been running, in one sentence. */
const freshness = computed(() => {
  const last = sample.value;
  if (!last) return t("overview.freshness.none");
  const time = formatClock(last.at);
  return uptime.value === null ? t("overview.freshness.sample", { time }) : t("overview.freshness.full", { uptime: formatSpan(uptime.value), time });
});

/** The same figures in one line, on a phone. */
const figures = computed(() => {
  const parts: string[] = [];
  if (snapshot.value.protos) parts.push(t("overview.figures.protos", { running: running.value, total: protos.value.length }));
  if (protosStore.nursery) parts.push(t("overview.figures.sessions", { n: sessions.value }, sessions.value));
  if (next.value) parts.push(t("overview.figures.next", { when: formatRelative(next.value.at, now.value) }));
  return parts.join(" · ");
});

/** The figure of the next Pulse: in how long, short. */
const nextIn = computed(() => (next.value ? formatSpan(Math.max(60, (next.value.at - now.value) / 1000), "short") : null));

/** The phrase of a metric of the server for a storm or heavy weather: its fact, what it means. */
function metricPhrase(state: "storm" | "heavy", fact: MetricFact) {
  const share = formatPercent(fact.share);
  const factText = t(`headline.${state}.${fact.metric}`, { share });
  if (fact.metric === "disk") return { fact: factText, text: t(`headline.${state}.diskText`, { used: formatBytes(fact.used ?? 0), total: formatBytes(fact.total ?? 0) }) };
  const top = fact.top;
  if (!top) return { fact: factText, text: t(`headline.${state}.alone`) };
  const used = fact.metric === "memory" ? formatBytes(top.used ?? 0) : formatPercent(top.share);
  return { fact: factText, text: t(`headline.${state}.${fact.metric}Text`, { proto: top.proto, used }) };
}

/** The title, the fact (the second line, in the tone of the state) and what it means. */
const phrase = computed(() => {
  const sky = headline.value;
  if (!sky) return null;
  switch (sky.state) {
    case "signal-lost": {
      const facts = { time: formatClock(sky.last), ago: formatRelative(sky.last, now.value) };
      const title = t("headline.signalLost.title");
      if (sky.cause === "docker") {
        return { title, fact: t("headline.signalLost.docker"), text: t("headline.signalLost.dockerText", { ...facts, error: sky.error ?? "" }) };
      }
      if (sky.cause === "none") return { title, fact: t("headline.signalLost.none"), text: t("headline.signalLost.noneText", facts) };
      return { title, fact: t("headline.signalLost.silent", { ago: facts.ago }), text: t("headline.signalLost.text", facts) };
    }
    case "storm":
      return { title: t("headline.storm.title"), ...metricPhrase("storm", sky.fact) };
    case "heavy":
      if (sky.cause === "metric") return { title: t("headline.heavy.title"), ...metricPhrase("heavy", sky.fact) };
      return {
        title: t("headline.heavy.title"),
        fact: t("headline.heavy.proto", { proto: sky.proto }),
        text: t("headline.heavy.protoText", { used: formatBytes(sky.used), limit: formatBytes(sky.limit) }),
      };
    case "turbulence": {
      const { proto, services, kills, others } = sky.fact;
      const parts: string[] = [];
      if (services.length > 0) parts.push(t("headline.turbulence.servicesText", { services: formatList(services) }, services.length));
      if (kills > 0) parts.push(t("headline.turbulence.killsText", { n: kills }, kills));
      if (others > 0) parts.push(t("headline.turbulence.others", { n: others }, others));
      return {
        title: t("headline.turbulence.title"),
        fact: services.length > 0 ? t("headline.turbulence.partly", { proto }) : t("headline.turbulence.killed", { proto }),
        text: parts.join(" "),
      };
    }
    case "calm": {
      const list = formatList(sky.kinds.map(({ kind, count }) => t(`headline.calm.kinds.${kind}`, { n: count }, count)));
      return { title: t("headline.calm.title"), fact: t("headline.calm.fact", { n: sky.count }, sky.count), text: t("headline.calm.text", { list }) };
    }
    case "on-hold":
      return {
        title: t("headline.onHold.title"),
        fact: t("headline.onHold.fact"),
        text: t("headline.onHold.text", { n: sky.skipped, time: sky.since === null ? "" : formatClock(sky.since) }, sky.skipped),
      };
    case "dawn":
      return { title: t("headline.dawn.title"), fact: t("headline.dawn.fact"), text: t("headline.dawn.text") };
    case "night":
      return { title: t("headline.night.title"), fact: t("headline.night.fact"), text: t("headline.night.text", { n: sky.protos }, sky.protos) };
    case "clear":
      return { title: t("headline.clear.title"), fact: t("headline.clear.fact"), text: t("headline.clear.text") };
  }
  return null;
});

/** An action under the phrase: a link to a page, or a button; the first one is filled. */
type Action =
  | { key: string; label: string; to: RouteLocationRaw }
  | { key: string; label: string; run: () => void; busy?: boolean }
  | { key: "new-proto" };

/** The actions of a metric of the server: free space on the disk, or open the Proto that uses the most. */
function metricActions(state: "storm" | "heavy", fact: MetricFact): Action[] {
  if (fact.metric === "disk") {
    return [
      { key: "clean", label: t(`headline.${state}.clean`), to: { name: "clean" } },
      { key: "volumes", label: t("headline.volumes"), to: { name: "volumes" } },
    ];
  }
  const list: Action[] = [];
  if (fact.top) list.push({ key: "open", label: t("headline.open", { proto: fact.top.proto }), to: { name: "proto", params: { name: fact.top.proto } } });
  list.push({ key: "protos", label: t("headline.protos"), to: { name: "protos" } });
  return list;
}

async function copyRequest() {
  try {
    await navigator.clipboard.writeText(t("nursery.examples.create"));
    toast.success(t("nursery.copied"));
  } catch {
    toast.error(t("shell.nursery.copyFailed"));
  }
}

const checking = ref(false);
watch(
  () => headline.value?.state,
  () => (checking.value = false),
);

const choices = computed<Action[]>(() => {
  const sky = headline.value;
  if (!sky) return [];
  switch (sky.state) {
    case "signal-lost":
      return [
        { key: "retry", label: t("headline.signalLost.retry"), run: () => window.location.reload() },
        { key: "check", label: t("headline.signalLost.check"), run: () => (checking.value = !checking.value) },
      ];
    case "storm":
      return metricActions("storm", sky.fact);
    case "heavy":
      if (sky.cause === "metric") return metricActions("heavy", sky.fact);
      return [{ key: "raise", label: t("headline.heavy.raise"), to: { name: "proto", params: { name: sky.proto } } }];
    case "turbulence": {
      const { proto, services } = sky.fact;
      const list: Action[] = [{ key: "open", label: t("headline.open", { proto }), to: { name: "proto", params: { name: proto } } }];
      if (services[0]) list.push({ key: "logs", label: t("headline.turbulence.logs"), to: { name: "logs", params: { name: proto, service: services[0] } } });
      return list;
    }
    case "calm":
      return [{ key: "review", label: t("headline.calm.review", { n: sky.count }, sky.count), to: { name: "inbox" } }];
    case "on-hold":
      return [
        {
          key: "resume",
          label: t("headline.onHold.resume"),
          busy: actions.running(ALL_PULSARS),
          run: () => void actions.runOnAllPulsars("pulsars-resume-all"),
        },
      ];
    case "dawn":
      return [{ key: "new-proto" }, { key: "copy", label: t("headline.dawn.copy"), run: () => void copyRequest() }];
    case "night":
      return [{ key: "protos", label: t("headline.protos"), to: { name: "protos" } }];
    case "clear":
      return [];
  }
  return [];
});

/** Takes the Device to the excerpt of the Inbox, just below, for the fact of a calm sky. */
function toInbox() {
  document.getElementById("inbox-excerpt")?.scrollIntoView({ behavior: "smooth", block: "start" });
}
</script>

<template>
  <section aria-labelledby="sky-headline" class="grid grid-cols-1 items-end gap-8 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] xl:gap-12">
    <div class="flex min-w-0 flex-col gap-3.5 md:gap-5">
      <!-- The word of the weather, live: a reader hears it change with the headline. -->
      <p class="m-0 inline-flex items-center gap-2 self-start font-mono text-[11px] leading-none font-medium tracking-[0.08em] uppercase" :class="tone" role="status">
        <span class="size-2 bg-current" aria-hidden="true" />
        <template v-if="headline">{{ t(`headline.states.${headline.state}`) }}</template>
        <template v-else>{{ t("headline.reading") }}</template>
        <span v-if="sample" class="md:hidden">· {{ formatClock(sample.at) }}</span>
      </p>

      <template v-if="phrase">
        <h1
          id="sky-headline"
          class="m-0 font-display text-[40px] leading-none font-semibold tracking-[-0.035em] break-words md:text-[56px] xl:text-[72px] xl:leading-[0.98]"
        >
          {{ phrase.title }}<br />
          <a v-if="headline?.state === 'calm'" href="#inbox-excerpt" class="no-underline hover:underline" :class="tone" @click.prevent="toInbox">{{ phrase.fact }}</a>
          <span v-else :class="tone">{{ phrase.fact }}</span>
        </h1>
        <p class="m-0 max-w-[560px] text-[15px] leading-normal text-mute md:text-base md:leading-[1.55]">{{ phrase.text }}</p>
      </template>
      <template v-else>
        <h1 id="sky-headline" class="sr-only">{{ t("overview.title") }}</h1>
        <Skeleton class="h-24 w-full max-w-xl md:h-36" />
        <Skeleton class="h-5 w-full max-w-md" />
      </template>

      <p v-if="figures" class="m-0 text-[15px] leading-normal text-mute md:hidden">{{ figures }}.</p>
      <p class="m-0 max-w-[560px] text-[13px] leading-normal text-faint md:text-sm">{{ freshness }}</p>

      <div v-if="choices.length > 0" class="flex flex-wrap gap-2">
        <template v-for="(choice, index) in choices" :key="choice.key">
          <NewProtoDialog v-if="choice.key === 'new-proto'" size="default" />
          <Button v-else-if="'to' in choice" as-child :variant="index === 0 ? 'default' : 'outline'" class="max-md:h-11">
            <RouterLink :to="choice.to">
              {{ choice.label }}
              <ArrowRight v-if="index === 0" aria-hidden="true" />
            </RouterLink>
          </Button>
          <Button
            v-else-if="'run' in choice"
            :variant="index === 0 ? 'default' : 'outline'"
            class="max-md:h-11"
            :disabled="choice.busy"
            :aria-expanded="choice.key === 'check' ? checking : undefined"
            :aria-controls="choice.key === 'check' ? 'signal-checks' : undefined"
            @click="choice.run"
          >
            {{ choice.label }}
          </Button>
        </template>
      </div>
      <ul
        v-if="checking && headline?.state === 'signal-lost'"
        id="signal-checks"
        class="m-0 grid max-w-[560px] list-disc gap-1.5 pl-5 text-sm leading-normal text-mute"
      >
        <li>{{ t("headline.signalLost.checks.wait") }}</li>
        <li>{{ t("headline.signalLost.checks.service") }}</li>
        <li>{{ t("headline.signalLost.checks.docker") }}</li>
      </ul>
    </div>

    <dl class="m-0 hidden flex-col md:flex">
      <div class="flex items-baseline gap-3 border-t border-line py-3">
        <dt class="eq-label">{{ t("overview.figures.protosLabel") }}</dt>
        <dd class="m-0 ml-auto font-display text-[22px] leading-none font-semibold tabular-nums">
          <template v-if="snapshot.protos">
            {{ formatNumber(running) }} <span class="text-[15px] text-faint">{{ t("overview.figures.protosOf", { total: formatNumber(protos.length) }) }}</span>
          </template>
          <span v-else class="text-faint">—</span>
        </dd>
      </div>
      <div class="flex items-baseline gap-3 border-t border-line py-3">
        <dt class="eq-label">{{ t("overview.figures.sessionsLabel") }}</dt>
        <dd class="m-0 ml-auto font-display text-[22px] leading-none font-semibold tabular-nums">
          <template v-if="protosStore.nursery">
            {{ formatNumber(sessions) }} <span class="text-[15px] text-faint">{{ t("overview.figures.live") }}</span>
          </template>
          <span v-else class="text-faint">—</span>
        </dd>
      </div>
      <div class="flex items-baseline gap-3 border-t border-line py-3">
        <dt class="eq-label">{{ t("overview.figures.nextLabel") }}</dt>
        <dd class="m-0 ml-auto min-w-0 truncate text-right font-display text-[22px] leading-none font-semibold tabular-nums">
          <template v-if="next">
            {{ nextIn }} <span class="text-[15px] text-faint" :title="`${next.pulsar} · ${next.proto}`">{{ next.pulsar }}</span>
          </template>
          <span v-else class="text-[15px] text-faint">{{ snapshot.pulsars?.paused ? t("overview.figures.paused") : t("overview.figures.none") }}</span>
        </dd>
      </div>
      <div class="flex items-baseline gap-3 border-y border-line py-3">
        <dt class="eq-label">{{ t("overview.figures.guestsLabel") }}</dt>
        <dd class="m-0 ml-auto font-display text-[22px] leading-none font-semibold tabular-nums">
          <template v-if="guests !== null">
            {{ formatNumber(guests) }} <span class="text-[15px] text-faint">{{ t("overview.figures.withAccess") }}</span>
          </template>
          <span v-else class="text-faint">—</span>
        </dd>
      </div>
    </dl>
  </section>
</template>
