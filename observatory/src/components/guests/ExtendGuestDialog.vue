<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { CalendarClock, LoaderCircle } from "@lucide/vue";
import { ALL_GUESTS } from "../../../shared/activity";
import type { AccessLength, Guest } from "../../../shared/guests";
import AccessLengthPicker from "@/components/guests/AccessLengthPicker.vue";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { guestEnd } from "@/lib/guests";
import { useActionsStore } from "@/stores/actions";
import { useGuestsStore } from "@/stores/guests";
import { useSessionStore } from "@/stores/session";

// Extends the access of a Guest, ended or not, by a length counted from now.
const open = defineModel<boolean>("open", { required: true });
const props = defineProps<{ guest: Guest | null }>();
const { t } = useI18n();
const actions = useActionsStore();
const guests = useGuestsStore();
const session = useSessionStore();
const length = ref<AccessLength | null>(null);
const busy = computed(() => actions.running(ALL_GUESTS));

async function submit() {
  if (!props.guest || !length.value || busy.value) return;
  if (await guests.run({ action: "guest-extend", proto: null, guest: props.guest.email }, { length: length.value })) open.value = false;
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-md">
      <form v-if="guest" class="grid gap-4" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle class="break-all">{{ t("guests.extendTitle", { email: guest.email }) }}</DialogTitle>
          <DialogDescription>{{ t("guests.extendDescription") }}</DialogDescription>
        </DialogHeader>
        <p class="text-sm">
          <span class="text-muted-foreground">{{ t("guests.expires") }} · </span>{{ guestEnd(guest, session.timezone) }}
        </p>
        <AccessLengthPicker id="extend-length" v-model="length" />
        <DialogFooter>
          <Button type="button" variant="ghost" @click="open = false">{{ t("common.cancel") }}</Button>
          <Button type="submit" :disabled="busy || length === null">
            <LoaderCircle v-if="busy" class="animate-spin" />
            <CalendarClock v-else />
            {{ t("guests.extend") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
