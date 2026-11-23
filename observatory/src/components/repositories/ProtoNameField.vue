<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle } from "@lucide/vue";
import type { SelectionCheck } from "../../../shared/repositories";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage } from "@/lib/api";

// The name of the Proto a repository of a connected account becomes (ADR 0035): that of the repository at first, changeable.
// One taken, reserved or invalid is told before the installation: the plan says it of the first, then the CLI checks again
// what the owner types (nebula proto install --check), and the installation waits for it.
const props = defineProps<{
  /** Why the name of the plan would be refused; null otherwise. */
  planError: string | null;
  /** The installation runs, or ran with it. */
  locked?: boolean;
}>();
const name = defineModel<string>({ required: true });
/** Whether the installation must wait: a name refused, or still being checked. */
const blocked = defineModel<boolean>("blocked", { required: true });

const { t } = useI18n();
const refused = ref(props.planError);
const checking = ref(false);
let timer: ReturnType<typeof setTimeout> | undefined;
let generation = 0;

const told = computed(() => (name.value ? refused.value : t("repositories.protoNameEmpty")));
const tell = () => (blocked.value = checking.value || told.value !== null);

async function check() {
  const current = ++generation;
  try {
    const path = `/repositories/${encodeURIComponent(name.value)}/check`;
    const { check: answer } = await api<{ check: SelectionCheck }>(path, { method: "POST", body: { selection: {} } });
    if (current !== generation) return;
    refused.value = answer.proto_error;
  } catch (caught) {
    if (current !== generation) return;
    refused.value = errorMessage(caught);
  }
  checking.value = false;
  tell();
}

watch(name, () => {
  clearTimeout(timer);
  // What an earlier check answers is of another name.
  generation++;
  refused.value = null;
  checking.value = name.value !== "";
  tell();
  if (name.value) timer = setTimeout(check, 350);
});
tell();
onBeforeUnmount(() => clearTimeout(timer));
</script>

<template>
  <div class="flex max-w-md flex-col gap-2">
    <Label for="proto-name">{{ t("repositories.protoName") }}</Label>
    <Input
      id="proto-name"
      :model-value="name"
      :disabled="locked"
      :aria-invalid="told !== null"
      aria-describedby="proto-name-note"
      autocapitalize="none"
      autocomplete="off"
      spellcheck="false"
      maxlength="63"
      class="font-mono"
      @update:model-value="(value) => (name = String(value).trim())"
    />
    <p id="proto-name-note" class="m-0 text-[13px] break-words" :class="told ? 'text-bad' : 'text-faint'" aria-live="polite">
      <span v-if="checking" class="flex items-center gap-2"><LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />{{ t("repositories.checking") }}</span>
      <template v-else>{{ told ?? t("repositories.protoNameHint") }}</template>
    </p>
  </div>
</template>
