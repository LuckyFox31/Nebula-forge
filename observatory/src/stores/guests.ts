import { defineStore } from "pinia";
import { ref } from "vue";
import type { ActionTarget } from "../../shared/activity";
import type { GuestsView } from "../../shared/guests";
import { api, errorMessage } from "@/lib/api";
import { useActionsStore } from "@/stores/actions";

// The Guests, as the state file of the server holds them: read when a page that shows them opens,
// and again after each of their actions.
export const useGuestsStore = defineStore("guests", () => {
  // null until first read.
  const view = ref<GuestsView | null>(null);
  const error = ref("");
  const loading = ref(false);
  const actions = useActionsStore();

  async function load() {
    loading.value = true;
    try {
      view.value = await api<GuestsView>("/guests");
      error.value = "";
    } catch (caught) {
      error.value = errorMessage(caught);
    }
    loading.value = false;
  }

  /** Runs an action on the Guests, then reads them again. Tells whether it succeeded. */
  async function run(target: Omit<ActionTarget, "service">, body?: unknown): Promise<boolean> {
    const succeeded = await actions.runOnGuests(target, body);
    if (succeeded) await load();
    return succeeded;
  }

  return { view, error, loading, load, run };
});
