<script setup lang="ts">
import { computed, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { Dices, Eye, EyeOff, LoaderCircle, RefreshCw, Save, TriangleAlert } from "@lucide/vue";
import { ENV_NAME, GENERATED_LENGTH, isEnvValue } from "../../../shared/env";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActionsStore } from "@/stores/actions";
import { useEnvStore } from "@/stores/env";

// Adds a variable to the .env of a Proto, or gives one (variable) a new value: typed, or generated at random by the
// CLI, never shown. The value is sent once, and never kept here once saved. Saving expects the .env as it was read:
// changed meanwhile, by the session maybe, it is refused, and the .env can be read again, what was typed kept.
const open = defineModel<boolean>("open", { required: true });
const props = defineProps<{
  proto: string;
  /** The variable to edit; null to add one. */
  variable: string | null;
}>();

const { t } = useI18n();
const id = useId();
const store = useEnvStore();
const actions = useActionsStore();
const busy = computed(() => actions.running(props.proto));

const name = ref("");
const value = ref("");
const generate = ref(false);
const shown = ref(false);
const changed = ref(false);

watch(open, (opened) => {
  if (!opened) return;
  name.value = props.variable ?? "";
  value.value = "";
  generate.value = false;
  shown.value = false;
  changed.value = false;
});

const formError = computed(() => {
  if (!ENV_NAME.test(name.value)) return t("variables.invalidName");
  if (props.variable === null && store.env(props.proto)?.variables.some((each) => each.name === name.value)) return t("variables.nameTaken");
  if (!generate.value && !isEnvValue(value.value)) return t("variables.valueNewline");
  return "";
});

async function save() {
  if (formError.value) return;
  const outcome = generate.value
    ? await store.change(props.proto, "env-generate", name.value)
    : await store.change(props.proto, "env-set", name.value, value.value);
  if (outcome === "succeeded") {
    value.value = "";
    open.value = false;
  } else if (outcome === "changed") {
    changed.value = true;
  }
}

async function reload() {
  await store.load(props.proto);
  changed.value = false;
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogScrollContent class="sm:max-w-lg">
      <form class="grid gap-4" autocomplete="off" @submit.prevent="save">
        <DialogHeader>
          <DialogTitle>{{ variable === null ? t("variables.addTitle") : t("variables.editTitle", { name: variable }) }}</DialogTitle>
          <DialogDescription>{{ t("variables.dialogDescription", { proto }) }}</DialogDescription>
        </DialogHeader>

        <div class="grid gap-1.5">
          <Label :for="`${id}-name`">{{ t("variables.name") }}</Label>
          <Input :id="`${id}-name`" v-model="name" :disabled="variable !== null" autocapitalize="characters" spellcheck="false" class="font-mono" placeholder="DATABASE_URL" />
        </div>

        <fieldset class="grid gap-2">
          <legend class="mb-1 text-sm font-medium">{{ t("variables.value") }}</legend>
          <div class="flex flex-wrap gap-2" role="radiogroup">
            <Button type="button" size="sm" :variant="generate ? 'outline' : 'secondary'" role="radio" :aria-checked="!generate" @click="generate = false">
              {{ t("variables.typeValue") }}
            </Button>
            <Button type="button" size="sm" :variant="generate ? 'secondary' : 'outline'" role="radio" :aria-checked="generate" @click="generate = true">
              <Dices />{{ t("variables.generateValue") }}
            </Button>
          </div>
          <div v-if="!generate" class="flex items-center gap-2">
            <Input
              :id="`${id}-value`"
              v-model="value"
              :type="shown ? 'text' : 'password'"
              autocomplete="new-password"
              autocapitalize="none"
              spellcheck="false"
              class="font-mono"
              :aria-label="t('variables.value')"
              :placeholder="t(variable === null ? 'variables.valuePlaceholder' : 'variables.valuePlaceholderEdit')"
            />
            <Button type="button" variant="ghost" size="icon-sm" :aria-label="t(shown ? 'variables.hideValue' : 'variables.showValue')" :title="t(shown ? 'variables.hideValue' : 'variables.showValue')" @click="shown = !shown">
              <EyeOff v-if="shown" />
              <Eye v-else />
            </Button>
          </div>
          <p v-else class="text-xs text-muted-foreground">{{ t("variables.generateHint", { n: GENERATED_LENGTH.default }) }}</p>
        </fieldset>

        <p v-if="formError && (name !== '' || variable !== null)" class="text-sm text-destructive" role="alert">{{ formError }}</p>
        <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-destructive" role="alert">
          <TriangleAlert class="size-4" aria-hidden="true" />
          {{ t("variables.changed") }}
          <Button type="button" variant="outline" size="sm" @click="reload"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" @click="open = false">{{ t("common.cancel") }}</Button>
          <Button type="submit" :disabled="busy || formError !== ''">
            <LoaderCircle v-if="busy" class="animate-spin" />
            <Save v-else />
            {{ t(variable === null ? "variables.add" : "variables.save") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogScrollContent>
  </Dialog>
</template>
