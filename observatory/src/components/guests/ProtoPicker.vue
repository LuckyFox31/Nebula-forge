<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { useProtosStore } from "@/stores/protos";

// The Protos of a Guest, picked one by one; "All the Protos" ticks those that exist now, never those
// created later.
const picked = defineModel<string[]>({ required: true });
const props = defineProps<{ id: string; invalid?: boolean }>();
const { t } = useI18n();
const protos = useProtosStore();
const names = computed(() => (protos.protos ?? []).map((proto) => proto.name));
const all = computed(() => names.value.length > 0 && names.value.every((name) => picked.value.includes(name)));

function toggle(name: string, on: boolean | "indeterminate") {
  picked.value = on === true ? [...new Set([...picked.value, name])] : picked.value.filter((candidate) => candidate !== name);
}

function toggleAll(on: boolean | "indeterminate") {
  picked.value = on === true ? [...names.value] : [];
}
</script>

<template>
  <fieldset class="grid gap-2" :aria-invalid="invalid || undefined">
    <legend class="mb-2 text-sm leading-none font-medium">{{ t("guests.protos") }}</legend>
    <p v-if="names.length === 0" class="text-sm text-muted-foreground">{{ t("guests.noProtos") }}</p>
    <template v-else>
      <div class="flex items-center gap-2">
        <Checkbox :id="`${props.id}-all`" :model-value="all" @update:model-value="toggleAll" />
        <Label :for="`${props.id}-all`" class="font-medium">{{ t("guests.allProtos") }}</Label>
      </div>
      <div class="grid max-h-48 gap-2 overflow-y-auto rounded-md border p-3 sm:grid-cols-2">
        <div v-for="name in names" :key="name" class="flex min-w-0 items-center gap-2">
          <Checkbox :id="`${props.id}-${name}`" :model-value="picked.includes(name)" @update:model-value="(on) => toggle(name, on)" />
          <Label :for="`${props.id}-${name}`" class="truncate font-normal">{{ name }}</Label>
        </div>
      </div>
      <p class="text-sm text-muted-foreground">{{ t("guests.allProtosHint") }}</p>
    </template>
  </fieldset>
</template>
