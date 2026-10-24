<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { ALL_PULSARS } from "../../../shared/activity";
import type { Proto } from "../../../shared/protos";
import { PULSE_DAYS, type ProtoPulses, type Pulsar, type PulsarsState, type PulseSummary } from "../../../shared/pulsars";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import PulsarDetail from "@/components/pulsars/PulsarDetail.vue";
import PulsarForm from "@/components/pulsars/PulsarForm.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { api, errorMessage } from "@/lib/api";
import { lastRan, pulseMoment, pulseTone, toneCounts, type PulseTone } from "@/lib/pulse-days";
import { useActionsStore } from "@/stores/actions";
import { useSessionStore } from "@/stores/session";
import { useSkyStore } from "@/stores/sky";

// The tab Pulsars of a Proto (spec #195, mockup Proto-pulsars): on the left New Pulsar, the switch that pauses or
// resumes the Pulsars of every Proto, and the Pulsars of the Proto, each with its kind, its next Pulse and its last
// twelve in squares; on the right the one of the address (/protos/:name/pulsars/:pulsar), else the first, with its
// Pulses of the last 90 days (GET /api/protos/:name/pulses, one read for all its Pulsars). On a phone, the list above.
// A Pulsar is created or edited in a side panel.
const props = defineProps<{ proto: Proto }>();
const { t, locale } = useI18n();
const route = useRoute();
const router = useRouter();
const actions = useActionsStore();
const session = useSessionStore();
const sky = useSkyStore();
const state = ref<PulsarsState | null>(null);
const history = ref<ProtoPulses | null>(null);
const error = ref("");
const historyError = ref("");
/** The time of the last read: the frieze and the moments count from it. */
const now = ref(Date.now());
// The form open: a new Pulsar, or the edit of one.
const form = ref<{ pulsar?: Pulsar } | null>(null);

/** The days of the frieze are those of the server, as the CLI counts its 90 days. */
const timeZone = computed(() => session.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone);
const asked = computed(() => (typeof route.params.pulsar === "string" ? route.params.pulsar : undefined));
const selected = computed(() => {
  const pulsars = state.value?.pulsars ?? [];
  return asked.value ? pulsars.find((pulsar) => pulsar.name === asked.value) : pulsars[0];
});
/** The Pulses of each Pulsar of the Proto, newest first. */
const pulsesOf = (name: string): PulseSummary[] => (history.value?.pulses ?? []).filter((pulse) => pulse.pulsar === name);

async function load() {
  const name = encodeURIComponent(props.proto.name);
  const [listed, pulses] = await Promise.allSettled([api<PulsarsState>(`/protos/${name}/pulsars`), api<ProtoPulses>(`/protos/${name}/pulses`)]);
  now.value = Date.now();
  if (listed.status === "fulfilled") {
    state.value = listed.value;
    error.value = "";
  } else error.value = errorMessage(listed.reason);
  if (pulses.status === "fulfilled") {
    history.value = pulses.value;
    historyError.value = "";
  } else historyError.value = errorMessage(pulses.reason);
}

async function toggleAll() {
  if (await actions.runOnAllPulsars(state.value?.paused ? "pulsars-resume-all" : "pulsars-pause-all")) {
    await load();
    void sky.loadPulsars();
  }
}

/** After an action on the Pulsar: read again, here and in the sky (counts, Inbox). */
async function changed() {
  await load();
  void sky.loadPulsars();
}

async function saved(name: string) {
  form.value = null;
  await changed();
  await router.replace({ name: "pulsar", params: { name: props.proto.name, pulsar: name } });
}

async function deleted() {
  await changed();
  await router.replace({ name: "proto-pulsars", params: { name: props.proto.name } });
}

/** When a Pulsar next runs, in the list: "03:00" today, else "Mon 06:00"; Paused while it or every Pulsar is. */
function next(pulsar: Pulsar): string {
  if (!pulsar.enabled || state.value?.paused) return t("pulsars.paused");
  if (!pulsar.next) return "—";
  const moment = pulseMoment(Date.parse(pulsar.next), now.value, timeZone.value, locale.value);
  return moment.relative === "today" ? moment.time : t("pulsars.at", { date: moment.date, time: moment.time });
}

/** What the strip of a Pulsar shows, for readers. */
function stripLabel(pulses: PulseSummary[]): string {
  if (pulses.length === 0) return t("pulsars.noPulse");
  const counts = toneCounts(pulses);
  const said = (["ok", "quota", "bad"] as const).filter((tone) => counts[tone] > 0).map((tone) => t(`pulsars.counts.${tone}`, { n: counts[tone] }, counts[tone]));
  return t("pulsars.strip", { counts: said.join(", ") });
}

const CELL: Record<PulseTone, string> = { ok: "bg-sky-3", quota: "bg-warn", bad: "bg-bad", skipped: "bg-sky-empty" };

onMounted(load);
watch(() => props.proto.name, () => {
  state.value = null;
  history.value = null;
  void load();
});
</script>

<template>
  <div>
    <TabColumns layout="split">
      <section class="flex min-w-0 flex-col gap-3.5" :aria-label="t('pulsars.ofProto', { name: proto.name })">
        <div class="flex gap-2">
          <Button class="flex-1 max-md:h-11" @click="form = {}">{{ t("pulsars.new") }}</Button>
          <Button
            v-if="state"
            variant="outline"
            class="max-md:h-11"
            :disabled="actions.running(ALL_PULSARS)"
            :title="state.paused ? t('pulsars.resumeAll') : t('pulsars.pauseAll')"
            @click="toggleAll"
          >
            {{ state.paused ? t("pulsars.resumeAllShort") : t("pulsars.pauseAllShort") }}
          </Button>
        </div>
        <p v-if="state?.paused" class="m-0 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] leading-normal text-ink" role="status">{{ t("pulsars.allPaused") }}</p>
        <p v-if="error" class="m-0 text-sm break-words text-bad" role="alert">{{ error }}</p>

        <div v-if="state === null && !error" class="flex flex-col gap-0.5" aria-hidden="true">
          <div v-for="index in 3" :key="index" class="h-16 animate-pulse rounded-lg bg-raise-2" />
        </div>
        <p v-else-if="state?.pulsars.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">{{ t("pulsars.empty", { name: proto.name }) }}</p>
        <ul v-else-if="state" class="m-0 flex list-none flex-col gap-0.5 p-0">
          <li v-for="pulsar in state.pulsars" :key="pulsar.name">
            <RouterLink
              :to="{ name: 'pulsar', params: { name: proto.name, pulsar: pulsar.name } }"
              replace
              class="flex min-h-13 flex-col gap-2 rounded-lg p-3 text-ink no-underline transition-colors outline-none focus-visible:outline-2 focus-visible:outline-highlight"
              :class="selected?.name === pulsar.name ? 'bg-nav-on' : 'hover:bg-raise-2'"
              :aria-current="selected?.name === pulsar.name ? 'true' : undefined"
            >
              <span class="flex min-w-0 items-center gap-2">
                <span class="min-w-0 truncate font-display text-[15px] leading-none font-semibold">{{ pulsar.name }}</span>
                <Badge variant="outline" class="text-mute">{{ t(`pulsars.kinds.${pulsar.kind}`) }}</Badge>
                <span class="ml-auto shrink-0 text-xs" :class="!pulsar.enabled || state.paused ? 'text-warn' : 'text-mute'">{{ next(pulsar) }}</span>
              </span>
              <span v-if="history" class="flex flex-wrap gap-0.5" role="img" :aria-label="stripLabel(lastRan(pulsesOf(pulsar.name), pulsar.name))">
                <span v-for="pulse in lastRan(pulsesOf(pulsar.name), pulsar.name)" :key="pulse.id" class="size-2" :class="CELL[pulseTone(pulse.status)]" />
              </span>
            </RouterLink>
          </li>
        </ul>
      </section>

      <template v-if="state && state.pulsars.length > 0" #aside>
        <PulsarDetail
          v-if="selected"
          :proto="proto.name"
          :pulsar="selected"
          :all-paused="state.paused"
          :pulses="history ? pulsesOf(selected.name) : historyError ? [] : null"
          :error="historyError"
          :now="now"
          :time-zone="timeZone"
          :days="history?.days ?? PULSE_DAYS"
          @changed="changed"
          @edit="form = { pulsar: selected }"
          @deleted="deleted"
        />
        <div v-else class="flex flex-col gap-1.5 rounded-xl bg-raise-2 px-3.5 py-3 text-sm">
          <p class="m-0 font-medium">{{ t("pulsars.gone", { name: asked ?? "", proto: proto.name }) }}</p>
          <p class="m-0 text-mute">{{ t("pulsars.pick") }}</p>
        </div>
      </template>
    </TabColumns>

    <Sheet :open="form !== null" @update:open="(open) => !open && (form = null)">
      <SheetContent class="w-full gap-0 sm:max-w-2xl">
        <SheetHeader class="border-b border-line">
          <SheetTitle>{{ form?.pulsar ? t("pulsarForm.editTitle", { name: form.pulsar.name }) : t("pulsarForm.newTitle", { proto: proto.name }) }}</SheetTitle>
          <SheetDescription>{{ t("pulsars.description") }}</SheetDescription>
        </SheetHeader>
        <div class="min-h-0 flex-1 overflow-y-auto">
          <PulsarForm v-if="form" :key="form.pulsar?.name ?? ':new'" :proto="proto.name" :pulsar="form.pulsar" @done="saved" @cancel="form = null" />
        </div>
      </SheetContent>
    </Sheet>
  </div>
</template>
