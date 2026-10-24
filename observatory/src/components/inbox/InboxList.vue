<script setup lang="ts">
import { ref } from "vue";
import type { Guest } from "../../../shared/guests";
import type { PulseSummary } from "../../../shared/pulsars";
import { RowList } from "@/components/equinox";
import ExtendGuestDialog from "@/components/guests/ExtendGuestDialog.vue";
import InboxRow from "@/components/inbox/InboxRow.vue";
import PulseReportSheet from "@/components/pulsars/PulseReportSheet.vue";
import type { InboxItem } from "@/lib/sky";

// Items of the Inbox as a list of Equinox, on its page or in its excerpt on the overview, with the two
// panels their actions open in place: the report of the last failed Pulse of a Pulsar, and the
// extension of the access of a Guest. An extended Guest leaves the list on its own: the sky reads the
// Guests again.
defineProps<{ items: InboxItem[]; now: number }>();
const report = ref<PulseSummary | null>(null);
const extending = ref(false);
const guest = ref<Guest | null>(null);

function extend(chosen: Guest) {
  guest.value = chosen;
  extending.value = true;
}
</script>

<template>
  <RowList>
    <InboxRow v-for="item in items" :key="item.id" :item="item" :now="now" @report="report = $event" @extend="extend" />
  </RowList>
  <PulseReportSheet :pulse="report" @close="report = null" />
  <ExtendGuestDialog v-model:open="extending" :guest="guest" />
</template>
