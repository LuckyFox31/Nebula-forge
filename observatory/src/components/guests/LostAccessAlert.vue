<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { CalendarClock, UserX } from "@lucide/vue";
import type { Guest } from "../../../shared/guests";
import AlertItem from "@/components/AlertItem.vue";
import { Button } from "@/components/ui/button";
import { guestEndRelative } from "@/lib/guests";

// A Guest whose access ended while it still has Protos: it opens none of them until extended.
defineProps<{ guest: Guest; now: number }>();
defineEmits<{ extend: [] }>();
const { t } = useI18n();
</script>

<template>
  <AlertItem :icon="UserX" tone="warning">
    <template #title>{{ guest.email }}</template>
    <p class="text-sm text-muted-foreground">{{ t("guests.lostAccess", { ended: guestEndRelative(guest, now), protos: guest.protos.join(", ") }) }}</p>
    <template #action>
      <Button variant="outline" size="sm" class="max-sm:h-11" :aria-label="t('guests.extendOne', { email: guest.email })" @click="$emit('extend')">
        <CalendarClock />
        {{ t("guests.extend") }}
      </Button>
    </template>
  </AlertItem>
</template>
