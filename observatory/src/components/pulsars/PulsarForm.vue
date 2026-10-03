<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle } from "@lucide/vue";
import { pulsarKey } from "../../../shared/activity";
import {
  DEFAULT_MAX_TURNS,
  DEFAULT_TIMEOUT,
  PULSAR_FIELDS,
  PULSAR_MODELS,
  type Pulsar,
  type PulsarForm,
  type PulsarKind,
} from "../../../shared/pulsars";
import ActionStatus from "@/components/ActionStatus.vue";
import PlanningPicker from "@/components/pulsars/PlanningPicker.vue";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useActionsStore } from "@/stores/actions";

// Creates a Pulsar on a Proto, or edits one (pulsar given), through nebula pulsar create or edit. The
// CLI judges each value: its refusal shows under the field it is about, any other under the form.
const props = defineProps<{ proto: string; pulsar?: Pulsar }>();
const emit = defineEmits<{ done: [name: string]; cancel: [] }>();
const { t } = useI18n();
const actions = useActionsStore();
const editing = computed(() => props.pulsar !== undefined);
const id = computed(() => `pulsar-${props.pulsar?.name ?? "new"}`);

const form = reactive({
  name: props.pulsar?.name ?? "",
  kind: (props.pulsar?.kind ?? "shell") as PulsarKind,
  // Each kind keeps its own text: switching back and forth loses neither.
  command: props.pulsar?.command ?? "",
  prompt: props.pulsar?.prompt ?? "",
  schedule: props.pulsar?.schedule ?? "",
  modify: props.pulsar?.modify ?? false,
  timeout: String(props.pulsar?.timeout ?? DEFAULT_TIMEOUT),
  maxTurns: String(props.pulsar?.max_turns ?? DEFAULT_MAX_TURNS),
  model: props.pulsar?.model ?? PULSAR_MODELS[0],
});

// The Pulsar of the last submit here: its outcome stays shown, whatever runs elsewhere.
const submitted = ref<string | null>(null);
const state = computed(() => {
  if (submitted.value === null) return undefined;
  const last = actions.states[pulsarKey(props.proto, submitted.value)];
  return last?.target.action === (editing.value ? "pulsar-edit" : "pulsar-create") ? last : undefined;
});
const busy = computed(() => state.value?.status === "running");

/** The refusal about a field, shown under it. */
function fieldError(field: string): string | null {
  return state.value?.status === "failed" && state.value.field === field ? state.value.message : null;
}
// A refusal about no field of the form shows under it.
const formError = computed(() => {
  if (state.value?.status !== "failed") return undefined;
  return (PULSAR_FIELDS as readonly string[]).includes(state.value.field ?? "") ? undefined : state.value;
});

/** A number field as typed: a whole number is sent as such, anything else as typed, for the API to refuse on its field. */
function whole(value: string): number | string {
  return /^\d+$/.test(value.trim()) ? Number(value.trim()) : value;
}

async function submit() {
  if (busy.value) return;
  const name = form.name.trim();
  const body: Omit<PulsarForm, "timeout" | "max_turns"> & { timeout: number | string; max_turns?: number | string } = {
    ...(editing.value ? {} : { name }),
    kind: form.kind,
    text: form.kind === "shell" ? form.command : form.prompt,
    schedule: form.schedule.trim(),
    modify: form.modify,
    timeout: whole(form.timeout),
    ...(form.kind === "claude" ? { model: form.model, max_turns: whole(form.maxTurns) } : {}),
  };
  submitted.value = name;
  const ok = await actions.runOnPulsar(props.proto, name, editing.value ? "pulsar-edit" : "pulsar-create", body);
  if (ok) emit("done", name);
}
</script>

<template>
  <form class="grid gap-5" @submit.prevent="submit">
    <div class="grid gap-4 sm:grid-cols-2">
      <div v-if="!editing" class="grid content-start gap-2">
        <Label :for="`${id}-name`">{{ t("pulsarForm.name") }}</Label>
        <Input
          :id="`${id}-name`"
          v-model="form.name"
          autocapitalize="none"
          autocomplete="off"
          spellcheck="false"
          required
          :aria-invalid="fieldError('name') !== null"
          :aria-describedby="`${id}-name-help`"
        />
        <p :id="`${id}-name-help`" class="text-xs text-muted-foreground">{{ t("pulsarForm.nameHint") }}</p>
        <p v-if="fieldError('name')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("name") }}</p>
      </div>
      <div class="grid content-start gap-2">
        <Label>{{ t("pulsarForm.kind") }}</Label>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          class="justify-start"
          :model-value="form.kind"
          @update:model-value="(value) => value && (form.kind = value as PulsarKind)"
        >
          <ToggleGroupItem value="shell" class="px-3">{{ t("pulsarForm.shell") }}</ToggleGroupItem>
          <ToggleGroupItem value="claude" class="px-3">{{ t("pulsarForm.claude") }}</ToggleGroupItem>
        </ToggleGroup>
        <p v-if="fieldError('kind')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("kind") }}</p>
      </div>
    </div>

    <div class="grid gap-2">
      <Label :for="`${id}-text`">{{ form.kind === "shell" ? t("pulsarForm.command") : t("pulsarForm.prompt") }}</Label>
      <Textarea
        v-if="form.kind === 'shell'"
        :id="`${id}-text`"
        v-model="form.command"
        rows="3"
        autocapitalize="none"
        spellcheck="false"
        required
        class="font-mono text-sm"
        :aria-invalid="fieldError('text') !== null"
      />
      <Textarea v-else :id="`${id}-text`" v-model="form.prompt" rows="5" required :aria-invalid="fieldError('text') !== null" />
      <p class="text-xs text-muted-foreground">{{ form.kind === "shell" ? t("pulsarForm.shellHint") : t("pulsarForm.claudeHint") }}</p>
      <p v-if="fieldError('text')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("text") }}</p>
    </div>

    <PlanningPicker :id="`${id}-planning`" v-model="form.schedule" :error="fieldError('schedule')" />

    <div class="flex items-start gap-2">
      <Checkbox :id="`${id}-modify`" v-model="form.modify" class="mt-0.5" :aria-invalid="fieldError('modify') !== null" />
      <div class="grid gap-1">
        <Label :for="`${id}-modify`">{{ t("pulsarForm.modify") }}</Label>
        <p class="text-xs text-muted-foreground">{{ t("pulsarForm.modifyHint", { name: form.name || "<name>" }) }}</p>
        <p v-if="fieldError('modify')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("modify") }}</p>
      </div>
    </div>

    <div class="grid gap-4 sm:grid-cols-3">
      <div class="grid content-start gap-2">
        <Label :for="`${id}-timeout`">{{ t("pulsarForm.timeout") }}</Label>
        <Input :id="`${id}-timeout`" v-model="form.timeout" inputmode="numeric" required :aria-invalid="fieldError('timeout') !== null" />
        <p v-if="fieldError('timeout')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("timeout") }}</p>
      </div>
      <template v-if="form.kind === 'claude'">
        <div class="grid content-start gap-2">
          <Label :for="`${id}-model`">{{ t("pulsarForm.model") }}</Label>
          <select
            :id="`${id}-model`"
            v-model="form.model"
            class="h-9 rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
            :aria-invalid="fieldError('model') !== null"
          >
            <option v-for="model in PULSAR_MODELS" :key="model" :value="model">{{ model === "default" ? t("pulsarForm.defaultModel") : model }}</option>
          </select>
          <p v-if="fieldError('model')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("model") }}</p>
        </div>
        <div class="grid content-start gap-2">
          <Label :for="`${id}-turns`">{{ t("pulsarForm.maxTurns") }}</Label>
          <Input :id="`${id}-turns`" v-model="form.maxTurns" inputmode="numeric" required :aria-invalid="fieldError('max_turns') !== null" />
          <p v-if="fieldError('max_turns')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("max_turns") }}</p>
        </div>
      </template>
    </div>

    <ActionStatus v-if="formError" :state="formError" />
    <div class="flex flex-wrap justify-end gap-2">
      <Button type="button" variant="ghost" @click="emit('cancel')">{{ t("common.cancel") }}</Button>
      <Button type="submit" :disabled="busy">
        <LoaderCircle v-if="busy" class="animate-spin" />
        {{ editing ? t("common.save") : t("common.create") }}
      </Button>
    </div>
  </form>
</template>
