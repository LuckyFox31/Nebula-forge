import { ref, watch } from "vue";
import type { PulsarsState } from "../../shared/pulsars";
import { api } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";
import { useProtosStore } from "@/stores/protos";

/**
 * How many Pulsars there are on all the Protos, and whether all are paused: read through the route
 * of the Pulsars of each Proto, again when the Protos or an action on the Pulsars change.
 */
export function usePulsarsSummary() {
  const protos = useProtosStore();
  const actions = useActionsStore();
  const total = ref<number | null>(null);
  const paused = ref<boolean | null>(null);
  let request = 0;

  async function load() {
    const names = (protos.protos ?? []).map((proto) => proto.name);
    const current = ++request;
    if (protos.protos === null) return;
    if (names.length === 0) {
      total.value = 0;
      paused.value = null;
      return;
    }
    const states = await Promise.allSettled(names.map((name) => api<PulsarsState>(`/protos/${encodeURIComponent(name)}/pulsars`)));
    if (current !== request) return;
    const read = states.flatMap((state) => (state.status === "fulfilled" ? [state.value] : []));
    total.value = read.reduce((sum, state) => sum + state.pulsars.length, 0);
    // The switch is global: every Proto tells the same.
    paused.value = read[0]?.paused ?? null;
  }

  watch(() => (protos.protos ?? []).map((proto) => proto.name).join(), () => void load(), { immediate: true });
  watch(
    () =>
      Object.values(actions.states).filter((state) => state.target.pulsar !== undefined || state.target.action.startsWith("pulsars-"))
        .map((state) => state.status)
        .join(),
    () => void load(),
  );
  return { total, paused };
}
