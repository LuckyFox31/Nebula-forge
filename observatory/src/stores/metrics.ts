import { defineStore } from "pinia";
import { ref, watch } from "vue";
import type { History, HistoryRange, ProtoMetrics, Sample } from "../../shared/metrics";
import { api, errorMessage } from "@/lib/api";
import { liveStream } from "@/lib/live";

// The metrics of the server and of each Proto: the last sample, live through server-sent events,
// and the history of the chosen range, read again at each new sample, once a minute. Without any
// sample yet (a fresh server), both wait for the first one.
export const useMetricsStore = defineStore("metrics", () => {
  // null until the first sample arrives: the Observatory samples once a minute.
  const latest = ref<Sample | null>(null);
  const range = ref<HistoryRange>("24h");
  const history = ref<History | null>(null);
  const historyError = ref("");
  // Only the answer to the last request counts: an older one may come back after it.
  let request = 0;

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
      void loadHistory();
    },
  });

  /** What a Proto uses in the last sample; undefined when none of its containers was running. */
  function protoMetrics(name: string): ProtoMetrics | undefined {
    return latest.value?.protos.find((proto) => proto.name === name);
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
    listen: live.listen,
    stop: live.stop,
  };
});
