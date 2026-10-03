import { defineStore } from "pinia";
import { ref } from "vue";
import { api, ApiError, setCsrfToken } from "@/lib/api";

export const useSessionStore = defineStore("session", () => {
  // null until the Observatory was asked whether this browser is logged in.
  const loggedIn = ref<boolean | null>(null);
  // The time zone of Nebula, in which the Pulsars run: given by the session.
  const timezone = ref<string | null>(null);

  function opened(csrfToken: string) {
    setCsrfToken(csrfToken);
    loggedIn.value = true;
  }

  function closed() {
    setCsrfToken("");
    loggedIn.value = false;
  }

  async function check() {
    try {
      const answer = await api<{ csrfToken: string; timezone: string }>("/session");
      timezone.value = answer.timezone;
      opened(answer.csrfToken);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) closed();
      else throw error;
    }
  }

  async function login(password: string) {
    opened((await api<{ csrfToken: string }>("/login", { method: "POST", body: { password } })).csrfToken);
    // The time zone of Nebula comes with the session: read once signed in. Should it not answer, the
    // session is open all the same, and the Planning shows no next runs until it is read again.
    await check().catch(() => {});
  }

  async function logout(everywhere = false) {
    await api(everywhere ? "/logout-all" : "/logout", { method: "POST" });
    closed();
  }

  return { loggedIn, timezone, check, login, logout, closed };
});
