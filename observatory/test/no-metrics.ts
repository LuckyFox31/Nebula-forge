import type { Metrics } from "../server/metrics.ts";

/** For the tests of the rest of the API: no sample yet, an empty history. */
export const noMetrics: Metrics = {
  subscribe: () => () => {},
  history: (range, step = null) => ({ range, step, bucketMs: 60 * 1000, from: 0, server: [], protos: {} }),
};
