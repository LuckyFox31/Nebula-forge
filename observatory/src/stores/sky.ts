import { defineStore } from "pinia";
import { computed, ref, shallowRef, watch } from "vue";
import type { PulsarsOverview } from "../../shared/pulsars";
import { api, errorMessage } from "@/lib/api";
import { readSky, type SkySnapshot } from "@/lib/sky";
import { useAccountStore } from "@/stores/account";
import { useActionsStore } from "@/stores/actions";
import { useGithubStore } from "@/stores/github";
import { useGuestsStore } from "@/stores/guests";
import { useMetricsStore } from "@/stores/metrics";
import { useProtosStore } from "@/stores/protos";

// The sky of Nebula, live (spec #195): the snapshot of what the stores know, read by the pure module
// lib/sky.ts. The single source of the Inbox and of the headline: the page Inbox, its excerpt and the
// headline on the overview, the count of the sidebar and the badge of the tab of the phone all read
// this store, never their own list.
//
// The shell starts it once framed (lib/shell-counts.ts): the Protos come live from their store, the
// Guests from theirs, the samples from the metrics, which this store listens to (without their
// history) so that the headline follows each sample on every page; the Pulsars of every Proto, which
// no stream sends, are read here, once a minute (a Pulse ends on its own), when the Protos change and
// after each action on a Pulsar; the GitHub connections too, which the server has GitHub read again when
// its last reading is old (ADR 0035), and when the access of a Proto changes; the account too, for a new
// version of Nebula the Forge noted (ADR 0040). A clock ticks every few
// seconds: a sample that stops coming is a lost signal within moments of its 3 minutes.

/** How often the Pulsars and the GitHub connections are read again. */
const REFRESH_MS = 60_000;
/** How often the clock of the ages and of the freshness of the sample ticks. */
const CLOCK_MS = 15_000;

/** What changes a snapshot before it is read: the switch of the weather of the demo mode alone sets one. */
export type SnapshotOverride = (snapshot: SkySnapshot) => SkySnapshot;

export const useSkyStore = defineStore("sky", () => {
  const protos = useProtosStore();
  const guests = useGuestsStore();
  const github = useGithubStore();
  const metrics = useMetricsStore();
  const actions = useActionsStore();
  const account = useAccountStore();
  // null until first read.
  const pulsars = ref<PulsarsOverview | null>(null);
  const pulsarsError = ref("");
  const now = ref(Date.now());
  /** When the samples were listened to since, for a signal lost without any sample; null while they are not. */
  const listening = ref<number | null>(null);
  /** Set by the demo mode only (components/overview/DemoWeather.vue): never on a real Nebula. */
  const override = shallowRef<SnapshotOverride | null>(null);
  let users = 0;
  let poller: ReturnType<typeof setInterval> | undefined;
  let clock: ReturnType<typeof setInterval> | undefined;
  // Only the answer to the last request counts: an older one may come back after it.
  let request = 0;

  async function loadPulsars() {
    const current = ++request;
    try {
      const answer = await api<PulsarsOverview>("/pulsars");
      if (current !== request) return;
      pulsars.value = answer;
      pulsarsError.value = "";
    } catch (caught) {
      if (current === request) pulsarsError.value = errorMessage(caught);
    }
  }

  /** What the stores know now, as the sky reads it (changed by the demo mode, if it says so). */
  const snapshot = computed<SkySnapshot>(() => {
    const read: SkySnapshot = {
      now: now.value,
      sample: metrics.latest,
      listening: listening.value,
      protos: protos.protos,
      pulsars: pulsars.value,
      guests: guests.view?.guests ?? null,
      connections: github.connections,
      disconnected: github.disconnected,
      available: account.available,
      recoveryKit: account.recoveryKit,
      base: account.base,
    };
    return override.value ? override.value(read) : read;
  });
  const sky = computed(() => readSky(snapshot.value));
  /** The Inbox, the most serious first. */
  const inbox = computed(() => sky.value.inbox);
  /** The weather of the headline; null while the Protos are not read yet. */
  const headline = computed(() => sky.value.headline);
  /** Whether every source of the Inbox was read once (or failed): an empty Inbox means nothing waits. */
  const ready = computed(
    () =>
      protos.protos !== null &&
      (guests.view !== null || guests.error !== "") &&
      (pulsars.value !== null || pulsarsError.value !== "") &&
      (github.connections !== null || github.error !== ""),
  );

  // A new or deleted Proto changes the Pulsars; an action on a Pulsar (run, pause, delete...) too.
  watch(
    () => (protos.protos ?? []).map((proto) => proto.name).join(),
    () => users > 0 && void loadPulsars(),
  );
  watch(
    () =>
      Object.values(actions.states)
        .filter((state) => state.status !== "running" && (state.target.pulsar !== undefined || state.target.action.startsWith("pulsars-")))
        .map((state) => `${state.target.action}:${state.target.proto}:${state.target.pulsar}:${state.status}`)
        .join(),
    () => users > 0 && void loadPulsars(),
  );
  // What GitHub said of the access of a Proto changed: that of its connection may have too.
  watch(
    () => (protos.protos ?? []).map(({ name, github_access: access }) => `${name}:${access?.connection}:${access?.cause}`).join(),
    () => users > 0 && void github.poll(),
  );
  // A sample is newer than the clock: the clock follows, so that its age is never counted from before it.
  watch(
    () => metrics.latest?.at,
    () => (now.value = Date.now()),
  );

  /** Keeps the sky live while a part of the interface needs it; returns the function that lets it go. */
  function start(): () => void {
    users++;
    if (users === 1) {
      void loadPulsars();
      void github.poll();
      void account.refresh();
      if (guests.view === null) void guests.load();
      metrics.listenSamples();
      listening.value = Date.now();
      poller = setInterval(() => {
        void loadPulsars();
        void github.poll();
        void account.refresh();
      }, REFRESH_MS);
      clock = setInterval(() => (now.value = Date.now()), CLOCK_MS);
    }
    let released = false;
    return () => {
      if (released) return;
      released = true;
      users--;
      if (users === 0) {
        clearInterval(poller);
        clearInterval(clock);
        metrics.stopSamples();
        listening.value = null;
      }
    };
  }

  return { pulsars, pulsarsError, now, listening, snapshot, sky, inbox, headline, ready, override, start, loadPulsars };
});
