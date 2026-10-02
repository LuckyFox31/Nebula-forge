import type { Metrics } from "../server/metrics.ts";

/** For the tests of the rest of the API: no sample yet, an empty history. */
export const noMetrics: Metrics = {
  subscribe: () => () => {},
  history: (range) => ({ range, bucketMs: 60 * 1000, server: [], protos: {} }),
};
