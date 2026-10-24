import { onMounted, onUnmounted, ref, shallowRef, toValue, watch, type MaybeRefOrGetter } from "vue";
import type { History, HistoryRange, HistoryStep } from "../../shared/metrics";
import type { PulseHistory } from "../../shared/pulsars";
import { api, errorMessage } from "@/lib/api";
import { useMetricsStore } from "@/stores/metrics";

// The histories a component draws by steps (the sky of the overview, the list of the Protos, the page
// of a Proto), read again at each new sample, once a minute, so that they follow it without reloading
// the page (spec #195). Each component that draws one calls its composable: it listens to the samples
// while the component is shown (the shell already does, for the headline), and reads its range again
// when a sample comes. The metrics come from GET /api/metrics/history, the Pulses of every Proto from
// GET /api/pulses/history (which asks the CLI: read at most once a minute, whatever the samples).

/** What a feed gives: the last answer (null until the first), why the last reading failed, or "". */
export interface Feed<T> {
  data: Readonly<{ value: T | null }>;
  error: Readonly<{ value: string }>;
  /** Reads it again now. */
  reload(): Promise<void>;
}

/** The Pulses are read through the CLI: not more often than this, even when samples come faster (demo). */
const PULSES_EVERY_MS = 60_000;

function useFeed<T>(path: () => string, minIntervalMs = 0): Feed<T> {
  const metrics = useMetricsStore();
  const data = shallowRef<T | null>(null);
  const error = ref("");
  // Only the answer to the last request counts: an older one may come back after it.
  let request = 0;
  let readAt = 0;

  async function reload() {
    const current = ++request;
    readAt = Date.now();
    try {
      const answer = await api<T>(path());
      if (current !== request) return;
      data.value = answer;
      error.value = "";
    } catch (caught) {
      if (current === request) error.value = errorMessage(caught);
    }
  }

  onMounted(() => {
    metrics.listenSamples();
    void reload();
  });
  onUnmounted(() => {
    request++;
    metrics.stopSamples();
  });
  // A new sample: the history has a new minute.
  watch(
    () => metrics.latest?.at,
    (at, before) => {
      if (at === undefined || at === before) return;
      if (Date.now() - readAt >= minIntervalMs) void reload();
    },
  );
  // Another range or step: read at once.
  watch(path, () => {
    data.value = null;
    void reload();
  });
  return { data, error, reload };
}

/** The history of the metrics of the server and of each Proto over a range, by steps, live. */
export function useMetricsHistory(range: MaybeRefOrGetter<HistoryRange>, step: MaybeRefOrGetter<HistoryStep>): Feed<History> {
  return useFeed<History>(() => `/metrics/history?range=${toValue(range)}&step=${toValue(step)}`);
}

/** The Pulses of every Proto counted by period over a range, by steps, live (at most once a minute). */
export function usePulseHistory(range: MaybeRefOrGetter<HistoryRange>, step: MaybeRefOrGetter<HistoryStep>): Feed<PulseHistory> {
  return useFeed<PulseHistory>(() => `/pulses/history?range=${toValue(range)}&step=${toValue(step)}`, PULSES_EVERY_MS);
}
