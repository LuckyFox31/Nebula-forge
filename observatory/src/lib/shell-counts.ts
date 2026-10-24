import { onMounted, onUnmounted, ref } from "vue";
import { isActive } from "../../shared/guests";
import { useGuestsStore } from "@/stores/guests";
import { useNavCountsStore } from "@/stores/nav-counts";
import { useProtosStore } from "@/stores/protos";

// The counts the shell provides itself, while it is mounted: the Protos, live, and the Guests who have an
// access now, read once the frame opens and again by the pages of the Guests. Other counts (the Inbox,
// #200) are provided by their own module with useNavCountsStore().provide.
export function useShellCounts() {
  const counts = useNavCountsStore();
  const protos = useProtosStore();
  const guests = useGuestsStore();
  // An access ends on its own: the count follows within a minute.
  const now = ref(Date.now());
  const ticker = setInterval(() => (now.value = Date.now()), 60_000);
  const removers = [
    counts.provide("protos", () => (protos.protos === null ? null : { value: protos.protos.length })),
    counts.provide("guests", () =>
      guests.view === null ? null : { value: guests.view.guests.filter((guest) => isActive(guest, now.value)).length },
    ),
  ];

  onMounted(() => {
    if (guests.view === null) void guests.load();
  });
  onUnmounted(() => {
    clearInterval(ticker);
    removers.forEach((remove) => remove());
  });
}
