import { defineStore } from "pinia";
import { computed, ref } from "vue";
import type { Account } from "../../shared/account";
import { api } from "@/lib/api";

// The account of the owner: their email, read once the frame opens, for the account block of the
// sidebar, the shared menu of the phone and the page Account.
export const useAccountStore = defineStore("account", () => {
  // null until read, or where the Observatory does not know it.
  const email = ref<string | null>(null);
  // The installed version of Nebula, for the page Account; null until read, or where unknown.
  const version = ref<string | null>(null);
  const loaded = ref(false);

  /** Reads the account once; a failure leaves the email unknown, the pages showing it without. */
  async function load() {
    if (loaded.value) return;
    try {
      const account = await api<Account>("/account");
      email.value = account.email;
      version.value = account.version;
      loaded.value = true;
    } catch {
      // Unknown: the account block shows "Owner" until it is read on the next frame.
    }
  }

  /** The initial of the owner, as the avatar of the account shows it; N, of Nebula, without an email. */
  const initial = computed(() => (email.value?.trim()[0] ?? "N").toUpperCase());

  return { email, version, loaded, initial, load };
});
