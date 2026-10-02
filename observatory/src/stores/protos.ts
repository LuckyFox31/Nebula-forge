import { defineStore } from "pinia";
import { ref } from "vue";
import type { Nursery, Proto, ProtosState } from "../../shared/protos";
import { liveStream } from "@/lib/live";

// The state of the Protos, live: the Observatory sends it at once, then at each change, through
// server-sent events. The pages that show it listen while they are open.
export const useProtosStore = defineStore("protos", () => {
  // null until the first state arrives.
  const protos = ref<Proto[] | null>(null);
  const nursery = ref<Nursery | null>(null);
  // Why the state cannot be read: the message of the nebula CLI.
  const error = ref("");
  const { connected, listen, stop } = liveStream("/api/protos/events", {
    protos(data) {
      ({ protos: protos.value, nursery: nursery.value } = data as ProtosState);
      error.value = "";
    },
    failure(data) {
      error.value = (data as { error: string }).error;
    },
  });

  return { protos, nursery, error, connected, listen, stop };
});
