<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { CalendarClock, TriangleAlert } from "@lucide/vue";
import type { Guest } from "../../../shared/guests";
import { Button } from "@/components/ui/button";
import { guestEndRelative } from "@/lib/guests";

// A Guest whose access ended while it still has Protos: it opens none of them until extended.
defineProps<{ guest: Guest; now: number }>();
defineEmits<{ extend: [] }>();
const { t } = useI18n();
</script>

<template>
  <div class="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md border border-warning/40 bg-warning/5 px-3 py-2" role="alert">
    <TriangleAlert class="size-4 shrink-0 text-warning" aria-hidden="true" />
    <p class="min-w-0 flex-1 text-sm">
      <span class="font-medium wrap-anywhere">{{ guest.email }}</span>
      · {{ t("guests.lostAccess", { ended: guestEndRelative(guest, now), protos: guest.protos.join(", ") }) }}
    </p>
    <Button variant="outline" size="sm" @click="$emit('extend')">
      <CalendarClock />
      {{ t("guests.extend") }}
    </Button>
  </div>
</template>
