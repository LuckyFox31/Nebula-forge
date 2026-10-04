<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle } from "@lucide/vue";
import { ALL_GUESTS } from "../../../shared/activity";
import type { Guest } from "../../../shared/guests";
import ProtoPicker from "@/components/guests/ProtoPicker.vue";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useActionsStore } from "@/stores/actions";
import { useGuestsStore } from "@/stores/guests";

// Gives a Guest exactly the Protos ticked: those unticked close at once.
const open = defineModel<boolean>("open", { required: true });
const props = defineProps<{ guest: Guest | null }>();
const { t } = useI18n();
const actions = useActionsStore();
const guests = useGuestsStore();
const picked = ref<string[]>([]);
const busy = computed(() => actions.running(ALL_GUESTS));

watch(open, (value) => {
  if (value && props.guest) picked.value = [...props.guest.protos];
});

async function submit() {
  if (!props.guest || busy.value) return;
  const protos = [...picked.value].sort();
  if (await guests.run({ action: "guest-protos", proto: null, guest: props.guest.email, protos }, { protos })) open.value = false;
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-lg">
      <form v-if="guest" class="grid gap-4" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle class="break-all">{{ t("guests.editProtosTitle", { email: guest.email }) }}</DialogTitle>
          <DialogDescription>{{ t("guests.editProtosDescription") }}</DialogDescription>
        </DialogHeader>
        <ProtoPicker id="edit-protos" v-model="picked" />
        <DialogFooter>
          <Button type="button" variant="ghost" @click="open = false">{{ t("common.cancel") }}</Button>
          <Button type="submit" :disabled="busy">
            <LoaderCircle v-if="busy" class="animate-spin" />
            {{ t("common.save") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
