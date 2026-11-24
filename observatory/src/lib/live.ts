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

  function close() {
    source?.close();
    source = null;
    if (retry) clearTimeout(retry);
    retry = null;
    connected.value = false;
  }

  function stop() {
    listeners = Math.max(0, listeners - 1);
    if (listeners === 0) close();
  }

  // Another site opens, GitHub among them: a page the browser keeps aside (back/forward cache) would hold its streams, and
  // over HTTP/1.1 a few of them take every connection the page it comes back to needs. Brought back, it opens them again.
  if (typeof window !== "undefined") {
    window.addEventListener("pagehide", close);
    window.addEventListener("pageshow", ({ persisted }) => {
      if (persisted && listeners > 0 && !source && !retry) open();
    });
  }

  return { connected, listen, stop };
}
