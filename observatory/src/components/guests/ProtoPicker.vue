<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { LockKeyhole } from "@lucide/vue";
import MonoLabel from "@/components/equinox/MonoLabel.vue";
import { useGuestsStore } from "@/stores/guests";
import { useProtosStore } from "@/stores/protos";

// The Protos of a Guest, picked one by one as pressed buttons (Equinox, Guests-invite): those that exist
// now, never those created later. A Proto whose Guests pass the second factor of Access shows a lock.
const picked = defineModel<string[]>({ required: true });
const props = defineProps<{ id: string; invalid?: boolean }>();
const { t } = useI18n();
const protos = useProtosStore();
const guests = useGuestsStore();
const names = computed(() => (protos.protos ?? []).map((proto) => proto.name));

/** Whether the Guests of that Proto pass the second factor too. */
function requiresMfa(name: string): boolean {
  return guests.view?.protos[name]?.requireMfa === true;
}

function toggle(name: string) {
  picked.value = picked.value.includes(name) ? picked.value.filter((candidate) => candidate !== name) : [...picked.value, name];
}
</script>

<template>
  <fieldset class="flex min-w-0 flex-col gap-2.5" :aria-invalid="invalid || undefined" :aria-describedby="`${props.id}-hint`">
    <MonoLabel as="legend" class="mb-2.5">{{ t("guests.protos") }}</MonoLabel>
    <p v-if="names.length === 0" class="text-sm text-mute">{{ t("guests.noProtos") }}</p>
    <div v-else class="flex flex-wrap gap-2" :class="{ 'rounded-lg shadow-[0_0_0_2px_var(--bad)]': invalid }">
      <button
        v-for="name in names"
        :key="name"
        type="button"
        :aria-pressed="picked.includes(name)"
        class="inline-flex h-10 max-w-full items-center gap-2 rounded-lg px-3.5 text-sm leading-none font-medium text-ink shadow-[inset_0_0_0_1px_var(--line)] transition-[background-color,box-shadow] outline-none hover:bg-raise-2 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-highlight aria-pressed:bg-nav-on aria-pressed:shadow-[inset_0_0_0_2px_var(--highlight)] max-sm:h-11"
        @click="toggle(name)"
      >
        <span class="truncate">{{ name }}</span>
        <template v-if="requiresMfa(name)">
          <LockKeyhole class="size-3.5 shrink-0 text-highlight" aria-hidden="true" />
          <span class="sr-only">({{ t("guestsPage.mfa") }})</span>
        </template>
      </button>
    </div>
    <p :id="`${props.id}-hint`" class="text-xs text-faint">{{ t("guestsPage.pickHint") }}</p>
  </fieldset>
</template>
