import { ref } from "vue";
import { useSessionStore } from "@/stores/session";

/**
 * A stream of server-sent events of the Observatory, open while at least one page listens. Each
 * event goes to its handler, with its data parsed. Call it inside the setup of a store.
 */
export function liveStream(url: string, handlers: Record<string, (data: unknown) => void>) {
  const session = useSessionStore();
  const connected = ref(false);
  let source: EventSource | null = null;
  let listeners = 0;
  let retry: ReturnType<typeof setTimeout> | null = null;

  function open() {
    const events = new EventSource(url);
    source = events;
    events.onopen = () => {
      connected.value = true;
    };
    for (const [event, handler] of Object.entries(handlers)) {
      events.addEventListener(event, (message) => handler(JSON.parse(message.data)));
    }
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

  return { connected, listen, stop };
}
