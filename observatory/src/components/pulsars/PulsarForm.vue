<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ChevronRight, LoaderCircle, Sparkles, SquareTerminal } from "@lucide/vue";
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
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useActionsStore } from "@/stores/actions";

// Creates a Pulsar on a Proto, or edits one (pulsar given), through nebula pulsar create or edit, in
// three questions: what it does, when it runs, and its options, folded away. The CLI judges each
// value: its refusal shows under the field it is about, any other under the form, and the options
// unfold when the refusal is about one of them.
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
const KINDS = [
  { kind: "shell" as const, icon: SquareTerminal, title: "pulsarForm.shell", description: "pulsarForm.shellDescription" },
  { kind: "claude" as const, icon: Sparkles, title: "pulsarForm.claude", description: "pulsarForm.claudeDescription" },
];
const OPTION_FIELDS = ["modify", "timeout", "model", "max_turns"];
const optionsOpen = ref(false);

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
  else if (OPTION_FIELDS.includes(state.value?.field ?? "")) optionsOpen.value = true;
}
</script>

<template>
  <form class="flex min-h-full flex-col" @submit.prevent="submit">
    <div class="grid flex-1 content-start gap-6 p-4">
      <div v-if="!editing" class="grid gap-1.5">
        <Label :for="`${id}-name`">{{ t("pulsarForm.name") }}</Label>
        <Input
          :id="`${id}-name`"
          v-model="form.name"
          autocapitalize="none"
          autocomplete="off"
          spellcheck="false"
          required
          placeholder="nightly-tests"
          :aria-invalid="fieldError('name') !== null"
          :aria-describedby="`${id}-name-help`"
        />
        <p :id="`${id}-name-help`" class="text-xs text-muted-foreground">{{ t("pulsarForm.nameHint") }}</p>
        <p v-if="fieldError('name')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("name") }}</p>
      </div>

      <section class="grid gap-3">
        <h3 class="text-sm font-semibold">1. {{ t("pulsarForm.whatTitle") }}</h3>
        <div class="grid gap-2 sm:grid-cols-2" role="radiogroup" :aria-label="t('pulsarForm.kind')">
          <button
            v-for="choice in KINDS"
            :key="choice.kind"
            type="button"
            role="radio"
            :aria-checked="form.kind === choice.kind"
            class="flex items-start gap-3 rounded-lg border p-3 text-left transition-colors hover:bg-muted/50 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
            :class="form.kind === choice.kind ? 'border-primary bg-primary/5 ring-1 ring-primary' : ''"
            @click="form.kind = choice.kind"
          >
            <component :is="choice.icon" class="mt-0.5 size-5 shrink-0" :class="form.kind === choice.kind ? 'text-primary' : 'text-muted-foreground'" aria-hidden="true" />
            <span class="grid gap-0.5">
              <span class="text-sm font-medium">{{ t(choice.title) }}</span>
              <span class="text-xs text-muted-foreground">{{ t(choice.description) }}</span>
            </span>
          </button>
        </div>
        <p v-if="fieldError('kind')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("kind") }}</p>
        <div class="grid gap-1.5">
          <Label :for="`${id}-text`" class="sr-only">{{ form.kind === "shell" ? t("pulsarForm.command") : t("pulsarForm.prompt") }}</Label>
          <Textarea
            v-if="form.kind === 'shell'"
            :id="`${id}-text`"
            v-model="form.command"
            rows="2"
            autocapitalize="none"
            spellcheck="false"
            required
            class="font-mono text-sm"
            :placeholder="t('pulsarForm.commandPlaceholder')"
            :aria-invalid="fieldError('text') !== null"
          />
          <Textarea
            v-else
            :id="`${id}-text`"
            v-model="form.prompt"
            rows="4"
            required
            :placeholder="t('pulsarForm.promptPlaceholder')"
            :aria-invalid="fieldError('text') !== null"
          />
          <p class="text-xs text-muted-foreground">{{ form.kind === "shell" ? t("pulsarForm.shellHint") : t("pulsarForm.claudeHint") }}</p>
          <p v-if="fieldError('text')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("text") }}</p>
        </div>
      </section>

      <section class="grid gap-3">
        <h3 class="text-sm font-semibold">2. {{ t("pulsarForm.whenTitle") }}</h3>
        <PlanningPicker :id="`${id}-planning`" v-model="form.schedule" :error="fieldError('schedule')" />
      </section>

      <Collapsible v-model:open="optionsOpen" as="section" class="grid gap-3">
        <CollapsibleTrigger
          type="button"
          class="flex w-fit items-center gap-1.5 rounded-sm text-sm font-semibold focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
        >
          <ChevronRight class="size-4 transition-transform" :class="{ 'rotate-90': optionsOpen }" aria-hidden="true" />
          3. {{ t("pulsarForm.moreOptions") }}
        </CollapsibleTrigger>
        <CollapsibleContent class="grid gap-4 pl-5">
          <div class="flex items-start justify-between gap-4">
            <div class="grid gap-0.5">
              <Label :for="`${id}-modify`">{{ t("pulsarForm.modify") }}</Label>
              <p class="text-xs text-muted-foreground">{{ t("pulsarForm.modifyHint", { name: form.name || "<name>" }) }}</p>
              <p v-if="fieldError('modify')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("modify") }}</p>
            </div>
            <Switch :id="`${id}-modify`" v-model="form.modify" :aria-invalid="fieldError('modify') !== null" />
          </div>

          <div class="grid gap-4 sm:grid-cols-2">
            <div class="grid min-w-0 content-start gap-1.5" :class="{ 'sm:col-span-2': form.kind === 'shell' }">
              <Label :for="`${id}-timeout`">{{ t("pulsarForm.timeout") }}</Label>
              <Input :id="`${id}-timeout`" v-model="form.timeout" inputmode="numeric" required :aria-invalid="fieldError('timeout') !== null" />
              <p v-if="fieldError('timeout')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("timeout") }}</p>
            </div>
            <template v-if="form.kind === 'claude'">
              <div class="order-first grid min-w-0 content-start gap-1.5 sm:col-span-2">
                <Label :for="`${id}-model`">{{ t("pulsarForm.model") }}</Label>
                <Select v-model="form.model">
                  <SelectTrigger :id="`${id}-model`" class="w-full" :aria-invalid="fieldError('model') !== null">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem v-for="model in PULSAR_MODELS" :key="model" :value="model">
                      {{ model === "default" ? t("pulsarForm.defaultModel") : model }}
                    </SelectItem>
                  </SelectContent>
                </Select>
                <p v-if="fieldError('model')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("model") }}</p>
              </div>
              <div class="grid min-w-0 content-start gap-1.5">
                <Label :for="`${id}-turns`">{{ t("pulsarForm.maxTurns") }}</Label>
                <Input :id="`${id}-turns`" v-model="form.maxTurns" inputmode="numeric" required :aria-invalid="fieldError('max_turns') !== null" />
                <p v-if="fieldError('max_turns')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("max_turns") }}</p>
              </div>
            </template>
          </div>
        </CollapsibleContent>
      </Collapsible>

      <ActionStatus v-if="formError" :state="formError" />
    </div>

    <!-- Always in view, however long the form. -->
    <div class="sticky bottom-0 flex justify-end gap-2 border-t bg-background px-4 py-3">
      <Button type="button" variant="ghost" @click="emit('cancel')">{{ t("common.cancel") }}</Button>
      <Button type="submit" :disabled="busy">
        <LoaderCircle v-if="busy" class="animate-spin" />
        {{ editing ? t("common.save") : t("common.create") }}
      </Button>
    </div>
  </form>
</template>
