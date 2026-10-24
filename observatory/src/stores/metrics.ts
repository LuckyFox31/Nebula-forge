import { defineStore } from "pinia";
import { ref, watch } from "vue";
import type { History, HistoryRange, ProtoMetrics, Sample } from "../../shared/metrics";
import { api, errorMessage } from "@/lib/api";
import { liveStream } from "@/lib/live";

// The metrics of the server and of each Proto: the last sample, live through server-sent events,
// and the history of the chosen range, read again at each new sample, once a minute, while a page
// shows it. Without any sample yet (a fresh server), both wait for the first one.
//
// Two ways to listen, on the same stream: listen() for a page that draws the history (its charts),
// listenSamples() for the sky (stores/sky.ts), which the shell keeps live on every page so that the
// headline never reads an old sample, and which needs no history.
export const useMetricsStore = defineStore("metrics", () => {
  // null until the first sample arrives: the Observatory samples once a minute.
  const latest = ref<Sample | null>(null);
  const range = ref<HistoryRange>("24h");
  const history = ref<History | null>(null);
  const historyError = ref("");
  // Only the answer to the last request counts: an older one may come back after it.
  let request = 0;
  // The pages that draw the history: without one, a sample does not read it again.
  let historyUsers = 0;

  async function loadHistory() {
    const current = ++request;
    try {
      const answer = await api<History>(`/metrics/history?range=${range.value}`);
      if (current !== request) return;
      history.value = answer;
      historyError.value = "";
    } catch (error) {
      if (current === request) historyError.value = errorMessage(error);
    }
  }

  const live = liveStream("/api/metrics/events", {
    sample(data) {
      latest.value = data as Sample;
      if (historyUsers > 0) void loadHistory();
    },
  });

  /** What a Proto uses in the last sample; undefined when none of its containers was running. */
  function protoMetrics(name: string): ProtoMetrics | undefined {
    return latest.value?.protos.find((proto) => proto.name === name);
  }

  /** Listens to the samples and keeps the history of the range up to date, until stop(). */
  function listen() {
    historyUsers++;
    // The stream may be open already, for the sky: its next sample is up to a minute away.
    if (latest.value) void loadHistory();
    live.listen();
  }

  function stop() {
    historyUsers = Math.max(0, historyUsers - 1);
    live.stop();
  }

  watch(range, () => {
    history.value = null;
    void loadHistory();
  });

  return {
    latest,
    range,
    history,
    historyError,
    protoMetrics,
    connected: live.connected,
    listen,
    stop,
    /** Listens to the samples alone, without the history, until stopSamples(). */
    listenSamples: live.listen,
    stopSamples: live.stop,
  };
});
