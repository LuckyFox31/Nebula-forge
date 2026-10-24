import { onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { isActive } from "../../shared/guests";
import { useGuestsStore } from "@/stores/guests";
import { useNavCountsStore } from "@/stores/nav-counts";
import { useProtosStore } from "@/stores/protos";
import { useSkyStore } from "@/stores/sky";

// The counts the shell provides itself, while it is mounted: the Protos, live, the Guests who have an
// access now, read once the frame opens and again by the pages of the Guests, and the Inbox, from the
// sky (stores/sky.ts), which the shell keeps live: the same list as the page Inbox and its excerpt.
export function useShellCounts() {
  const counts = useNavCountsStore();
  const protos = useProtosStore();
  const guests = useGuestsStore();
  const sky = useSkyStore();
  const { t } = useI18n();
  // Reads the Guests once the frame opens, and the Pulsars of every Proto once a minute.
  const release = sky.start();
  // An access ends on its own: the count follows within a minute.
  const now = ref(Date.now());
  const ticker = setInterval(() => (now.value = Date.now()), 60_000);
  const removers = [
    counts.provide("protos", () => (protos.protos === null ? null : { value: protos.protos.length })),
    counts.provide("guests", () =>
      guests.view === null ? null : { value: guests.view.guests.filter((guest) => isActive(guest, now.value)).length },
    ),
    // What waits on the owner: a chip in the sidebar and the shared menu, a badge on the tab of the phone.
    counts.provide("inbox", () => {
      const count = sky.inbox.length;
      return { value: count, tone: "warn", label: t("inbox.count", { n: count }, count) };
    }),
  ];

  onUnmounted(() => {
    clearInterval(ticker);
    release();
    removers.forEach((remove) => remove());
  });
}
