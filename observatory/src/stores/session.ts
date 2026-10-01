import { defineStore } from "pinia";
import { ref } from "vue";
import { api, ApiError, setCsrfToken } from "@/lib/api";

export const useSessionStore = defineStore("session", () => {
  // null until the Observatory was asked whether this browser is logged in.
  const loggedIn = ref<boolean | null>(null);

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
      opened((await api<{ csrfToken: string }>("/session")).csrfToken);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) closed();
      else throw error;
    }
  }

  async function login(password: string) {
    opened((await api<{ csrfToken: string }>("/login", { method: "POST", body: { password } })).csrfToken);
  }

  async function logout(everywhere = false) {
    await api(everywhere ? "/logout-all" : "/logout", { method: "POST" });
    closed();
  }

  return { loggedIn, check, login, logout, closed };
});
