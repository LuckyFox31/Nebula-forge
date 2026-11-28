import { defineStore } from "pinia";
import { computed, ref } from "vue";
import type { Account, AvailableVersion, BaseParts, RecoveryKitStatus } from "../../shared/account";
import { api } from "@/lib/api";

// The account of the owner: their email, read once the frame opens, for the account block of the
// sidebar, the shared menu of the phone and the page Account. With it, the version of Nebula installed and
// the one sudo nebula update would propose, read again with the sky (stores/sky.ts) for the Inbox.
export const useAccountStore = defineStore("account", () => {
  // null until read, or where the Observatory does not know it.
  const email = ref<string | null>(null);
  // The installed version of Nebula, for the page Account; null until read, or where unknown.
  const version = ref<string | null>(null);
  // A new version of Nebula, which the owner installs over SSH; null until read, or when there is none.
  const available = ref<AvailableVersion | null>(null);
  // The last Recovery Kit against the configuration; null until read, or where the Forge did not say.
  const recoveryKit = ref<RecoveryKitStatus | null>(null);
  // Whether the backups and the alerts are set up, for the Inbox; null until read, or where the Forge does not say.
  const base = ref<BaseParts | null>(null);
  const loaded = ref(false);

  /** Reads the account once; a failure leaves the email unknown, the pages showing it without. */
  async function load() {
    if (loaded.value) return;
    await refresh();
  }

  /** Reads the account again: a check of the Forge or an update changes the versions. */
  async function refresh() {
    try {
      const account = await api<Account>("/account");
      email.value = account.email;
      version.value = account.version;
      available.value = account.available;
      recoveryKit.value = account.recoveryKit ?? null;
      base.value = account.base ?? null;
      loaded.value = true;
    } catch {
      // Unknown: the account block shows "Owner" until it is read on the next frame.
    }
  }

  /** The initial of the owner, as the avatar of the account shows it; N, of Nebula, without an email. */
  const initial = computed(() => (email.value?.trim()[0] ?? "N").toUpperCase());

  return { email, version, available, recoveryKit, base, loaded, initial, load, refresh };
});
