import { defineStore } from "pinia";
import { ref } from "vue";
import type { Proto } from "../../shared/protos";
import { useSessionStore } from "@/stores/session";

// The state of the Protos, live: the Observatory sends it at once, then at each change, through
// server-sent events. The pages that show it listen while they are open.
export const useProtosStore = defineStore("protos", () => {
  const session = useSessionStore();
  // null until the first state arrives.
  const protos = ref<Proto[] | null>(null);
  // Why the state cannot be read: the message of the nebula CLI.
  const error = ref("");
  const connected = ref(false);
  let source: EventSource | null = null;
  let listeners = 0;
  let retry: ReturnType<typeof setTimeout> | null = null;

  function open() {
    const events = new EventSource("/api/protos/events");
    source = events;
    events.onopen = () => {
      connected.value = true;
    };
    events.addEventListener("protos", (event) => {
      protos.value = (JSON.parse(event.data) as { protos: Proto[] }).protos;
      error.value = "";
    });
    events.addEventListener("failure", (event) => {
      error.value = (JSON.parse(event.data) as { error: string }).error;
    });
    events.onerror = () => {
      connected.value = false;
      // The browser connects again by itself, unless the Observatory refused the stream.
      if (events.readyState !== EventSource.CLOSED || source !== events) return;
      source = null;
      void reconnect();
    };
  }

  async function reconnect() {
    try {
      // Logged out, from this Device or another one: the session store says so, and App.vue goes
      // to the login page.
      await session.check();
    } catch {
      // The Observatory does not answer: try again below.
    }
    if (session.loggedIn && listeners > 0) retry = setTimeout(() => {
      retry = null;
      if (listeners > 0 && !source) open();
    }, 3000);
  }

  function listen() {
    listeners++;
    if (!source && !retry) open();
  }

  function stop() {
    listeners = Math.max(0, listeners - 1);
    if (listeners > 0) return;
    source?.close();
    source = null;
    if (retry) clearTimeout(retry);
    retry = null;
    connected.value = false;
  }

  return { protos, error, connected, listen, stop };
});
