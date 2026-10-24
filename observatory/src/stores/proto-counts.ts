import { defineStore } from "pinia";
import { ref, shallowRef } from "vue";
import { chartsPath, type ChartList } from "../../shared/charts";
import type { Volume } from "../../shared/docker";
import { api } from "@/lib/api";

// What the tabs of the page of a Proto count and no other store already holds (lib/proto-tabs.ts): the
// volumes of every compose project and the Charts of each Proto. The page reads them when it opens a
// Proto; the Volumes and Charts tabs give theirs back each time they read their own list (note…), so
// that the count beside the tab follows what the tab shows. The services, Previews, Pulsars, Guests and
// variables come from their own stores (protos, sky, guests, env).
export const useProtoCountsStore = defineStore("proto-counts", () => {
  /** The volumes of every compose project; null until first read, or when unreadable. */
  const volumes = shallowRef<Pick<Volume, "proto">[] | null>(null);
  /** How many Charts each Proto has, by name; absent until read. */
  const charts = ref<Record<string, number>>({});

  /** Reads the volumes and the Charts of a Proto again; a failure leaves the count unknown, the tab tells why. */
  async function load(proto: string) {
    await Promise.all([
      api<{ volumes: Volume[] }>("/volumes").then(
        (answer) => noteVolumes(answer.volumes),
        () => undefined,
      ),
      api<{ charts: ChartList }>(chartsPath(proto)).then(
        (answer) => noteCharts(proto, answer.charts.charts.length),
        () => undefined,
      ),
    ]);
  }

  /** The volumes the Volumes tab just read. */
  function noteVolumes(read: Pick<Volume, "proto">[]) {
    volumes.value = read;
  }

  /** The Charts the Charts tab just read. */
  function noteCharts(proto: string, count: number) {
    charts.value = { ...charts.value, [proto]: count };
  }

  return { volumes, charts, load, noteVolumes, noteCharts };
});
