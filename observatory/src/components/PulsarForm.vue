<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { DEFAULT_MAX_TURNS, DEFAULT_TIMEOUT, PULSAR_MODELS, type Pulsar, type PulsarForm, type PulsarKind } from "../../shared/pulsars";
import { actionKey } from "../../shared/activity";
import ActionStatus from "@/components/ActionStatus.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActionsStore } from "@/stores/actions";

// Creates a Pulsar on a Proto, or edits one (pulsar given), through nebula pulsar create or edit. The
// CLI judges each value: its refusal shows under the field it is about, any other under the form.
const props = defineProps<{ proto: string; pulsar?: Pulsar }>();
const emit = defineEmits<{ done: []; cancel: [] }>();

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
  const last = actions.states[actionKey({ action: "pulsar-create", proto: props.proto, service: null, pulsar: submitted.value })];
  return last?.target.action === (editing.value ? "pulsar-edit" : "pulsar-create") ? last : undefined;
});
const busy = computed(() => state.value?.status === "running");

/** The refusal about a field, shown under it. */
function fieldError(field: string): string | null {
  return state.value?.status === "failed" && state.value.field === field ? state.value.message : null;
}
// A refusal about no field, or a field the form does not show, shows under the form.
const formError = computed(() => {
  const shown = ["name", "kind", "text", "schedule", "modify", "timeout", "max_turns", "model"];
  return state.value && !(state.value.status === "failed" && shown.includes(state.value.field ?? "")) ? state.value : undefined;
});

/** A number field as typed: a whole number is sent as such, anything else as typed, for the CLI to refuse on its field. */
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
  if (ok) emit("done");
}

const fieldClass =
  "w-full min-w-0 rounded-md border border-input bg-transparent px-3 py-2 text-base shadow-xs outline-none transition-[color,box-shadow] focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-[3px] aria-invalid:border-destructive";
</script>

<template>
  <form class="grid gap-4 rounded-lg border p-4" @submit.prevent="submit">
    <div v-if="!editing" class="grid gap-2">
      <Label :for="`${id}-name`">Name</Label>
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
      <p :id="`${id}-name-help`" class="text-sm text-muted-foreground">
        Lowercase letters, digits and dashes; it names its reports and its branch.
      </p>
      <p v-if="fieldError('name')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("name") }}</p>
    </div>

    <div class="grid gap-2">
      <Label :for="`${id}-kind`">Kind</Label>
      <select :id="`${id}-kind`" v-model="form.kind" :class="[fieldClass, 'h-10 py-1']" :aria-invalid="fieldError('kind') !== null">
        <option value="shell">Shell command</option>
        <option value="claude">Prompt for Claude</option>
      </select>
      <p v-if="fieldError('kind')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("kind") }}</p>
    </div>

    <div class="grid gap-2">
      <Label :for="`${id}-text`">{{ form.kind === "shell" ? "Command" : "Prompt" }}</Label>
      <textarea
        v-if="form.kind === 'shell'"
        :id="`${id}-text`"
        v-model="form.command"
        rows="3"
        autocapitalize="none"
        spellcheck="false"
        required
        :class="[fieldClass, 'font-mono text-sm']"
        :aria-invalid="fieldError('text') !== null"
      />
      <textarea
        v-else
        :id="`${id}-text`"
        v-model="form.prompt"
        rows="5"
        required
        :class="fieldClass"
        :aria-invalid="fieldError('text') !== null"
      />
      <p class="text-sm text-muted-foreground">
        {{
          form.kind === "shell"
            ? "Run by bash as dev, in a throwaway clone of the Proto."
            : "Run by claude -p in a throwaway clone of the Proto; Claude may neither push nor use gh."
        }}
      </p>
      <p v-if="fieldError('text')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("text") }}</p>
    </div>

    <div class="grid gap-2">
      <Label :for="`${id}-schedule`">Schedule</Label>
      <Input
        :id="`${id}-schedule`"
        v-model="form.schedule"
        class="font-mono"
        placeholder="*-*-* 03:00:00"
        autocapitalize="none"
        autocomplete="off"
        spellcheck="false"
        required
        :aria-invalid="fieldError('schedule') !== null"
      />
      <p class="text-sm text-muted-foreground">
        OnCalendar= of systemd, in the time zone of Nebula: <code>*-*-* 03:00:00</code> every night,
        <code>Mon *-*-* 09:00:00</code> every Monday, <code>hourly</code>.
      </p>
      <p v-if="fieldError('schedule')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("schedule") }}</p>
    </div>

    <div class="grid gap-2">
      <label class="flex items-start gap-2 text-sm">
        <input v-model="form.modify" type="checkbox" class="mt-0.5 size-4" :aria-invalid="fieldError('modify') !== null" />
        <span>
          May modify: its changes come as a single draft pull request from the branch
          <code>pulsar/{{ form.name || "<name>" }}</code>, never on the default branch. Only on a Proto with a repository on GitHub.
        </span>
      </label>
      <p v-if="fieldError('modify')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("modify") }}</p>
    </div>

    <div class="grid gap-4 sm:grid-cols-3">
      <div class="grid content-start gap-2">
        <Label :for="`${id}-timeout`">Timeout (minutes)</Label>
        <Input :id="`${id}-timeout`" v-model="form.timeout" inputmode="numeric" required :aria-invalid="fieldError('timeout') !== null" />
        <p v-if="fieldError('timeout')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("timeout") }}</p>
      </div>
      <template v-if="form.kind === 'claude'">
        <div class="grid content-start gap-2">
          <Label :for="`${id}-model`">Model</Label>
          <select :id="`${id}-model`" v-model="form.model" :class="[fieldClass, 'h-10 py-1']" :aria-invalid="fieldError('model') !== null">
            <option v-for="model in PULSAR_MODELS" :key="model" :value="model">
              {{ model === "default" ? "default (of the subscription)" : model }}
            </option>
          </select>
          <p v-if="fieldError('model')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("model") }}</p>
        </div>
        <div class="grid content-start gap-2">
          <Label :for="`${id}-turns`">Max turns</Label>
          <Input :id="`${id}-turns`" v-model="form.maxTurns" inputmode="numeric" required :aria-invalid="fieldError('max_turns') !== null" />
          <p v-if="fieldError('max_turns')" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ fieldError("max_turns") }}</p>
        </div>
      </template>
    </div>

    <div class="flex flex-wrap gap-2">
      <Button type="submit" size="sm" :disabled="busy">{{ editing ? "Save" : "Create" }}</Button>
      <Button type="button" variant="ghost" size="sm" @click="emit('cancel')">Cancel</Button>
    </div>
    <ActionStatus v-if="formError" :state="formError" />
  </form>
</template>
