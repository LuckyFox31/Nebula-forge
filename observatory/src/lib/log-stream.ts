import { onUnmounted, ref, shallowRef } from "vue";
import type { LogMessage } from "../../shared/logs";
import { appendLines } from "@/lib/logs";
import { useSessionStore } from "@/stores/session";

// How long a refused stream waits before it opens again.
const RETRY_MS = 3000;

/** The data of an event of the stream of the logs. */
function data<E extends LogMessage["event"]>(message: MessageEvent<string>) {
  return JSON.parse(message.data) as Extract<LogMessage, { event: E }>["data"];
}

export type LogState = "connecting" | "live" | "reconnecting" | "ended" | "failed";

/**
 * The logs of a service of a Proto, live: its last lines, then the new ones, while the page is open.
 * Paused, the new lines wait aside, and show on resume. Leaving the page closes the stream, which
 * stops the follow on the server. Call it inside the setup of a page.
 */
export function useLogStream(proto: string, service: string) {
  const session = useSessionStore();
  const url = `/api/protos/${encodeURIComponent(proto)}/services/${encodeURIComponent(service)}/logs/events`;
  const lines = shallowRef<string[]>([]);
  const pending = shallowRef<string[]>([]);
  const paused = ref(false);
  const state = ref<LogState>("connecting");
  const error = ref("");
  let source: EventSource | null = null;
  let retry: ReturnType<typeof setTimeout> | null = null;
  // The page was left: nothing opens again.
  let left = false;
  // Reconnected while paused: the lines on screen stay until resume, then the new ones replace them.
  let replaceOnResume = false;

  function open() {
    close();
    state.value = "connecting";
    error.value = "";
    const events = new EventSource(url);
    source = events;
    events.onopen = () => {
      // Each connection starts again with the last lines: those shown before would come twice.
      pending.value = [];
      if (paused.value) replaceOnResume = true;
      else lines.value = [];
      state.value = "live";
    };
    events.addEventListener("lines", (message) => {
      const added = data<"lines">(message).lines;
      if (paused.value) pending.value = appendLines(pending.value, added);
      else lines.value = appendLines(lines.value, added);
    });
    events.addEventListener("end", () => {
      close();
      state.value = "ended";
    });
    events.addEventListener("failure", (message) => {
      close();
      state.value = "failed";
      error.value = data<"failure">(message).error;
    });
    events.onerror = () => {
      if (source !== events) return;
      // The browser connects again by itself, unless the Observatory refused the stream.
      if (events.readyState !== EventSource.CLOSED) {
        state.value = "reconnecting";
        return;
      }
      source = null;
      void reconnect();
    };
  }

  async function reconnect() {
    state.value = "reconnecting";
    try {
      // Logged out, from this Device or another one: the session store says so, and App.vue goes
      // to the login page.
      await session.check();
    } catch {
      // The Observatory does not answer: try again below.
    }
    if (session.loggedIn && !left) {
      retry = setTimeout(() => {
        retry = null;
        open();
      }, RETRY_MS);
    }
  }

  function close() {
    source?.close();
    source = null;
    if (retry) clearTimeout(retry);
    retry = null;
  }

  function pause() {
    paused.value = true;
  }

  function resume() {
    lines.value = replaceOnResume ? pending.value : appendLines(lines.value, pending.value);
    replaceOnResume = false;
    pending.value = [];
    paused.value = false;
  }

  // As liveStream does: a page kept aside by the browser holds no stream.
  function reopen({ persisted }: PageTransitionEvent) {
    if (persisted && state.value !== "ended" && state.value !== "failed") open();
  }

  open();
  window.addEventListener("pagehide", close);
  window.addEventListener("pageshow", reopen);
  onUnmounted(() => {
    left = true;
    window.removeEventListener("pagehide", close);
    window.removeEventListener("pageshow", reopen);
    close();
  });

  return { lines, pending, paused, state, error, pause, resume, restart: open };
}
