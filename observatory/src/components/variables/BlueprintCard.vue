<script setup lang="ts">
import { computed, ref, useId } from "vue";
import { useI18n } from "vue-i18n";
import { FileOutput, ListPlus, RefreshCw, TriangleAlert } from "@lucide/vue";
import { undeclared } from "../../../shared/blueprint";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import SideCard from "@/components/proto-page/SideCard.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { blueprintFigures } from "@/lib/proto-data-tabs";
import { useActionsStore } from "@/stores/actions";
import { useBlueprintStore } from "@/stores/blueprint";
import { useEnvStore } from "@/stores/env";

// The Blueprint of a Proto (ADR 0033), its nebula.blueprint.yml, as the card beside its variables (spec #195, mockup
// Proto-variables): what it is for, whether it is valid, how many variables it declares and how many of the .env it does
// not declare yet, its errors with their lines and the keys it ignores. Export writes it from the state of the Proto, never
// a value, never committed: its author reads it, then commits it. Update adds the names of the variables of the .env it
// does not declare yet, each to provide, never a value; it creates the Blueprint without one. Neither is possible on a
// Blueprint nebula would not write back whole: invalid, newer, or with keys it does not know.
const props = defineProps<{ proto: string }>();

const { t } = useI18n();
const id = useId();
const store = useBlueprintStore();
const actions = useActionsStore();
const envs = useEnvStore();
const blueprint = computed(() => store.blueprint(props.proto));
const check = computed(() => blueprint.value?.check ?? null);
const busy = computed(() => actions.running(props.proto));
const exporting = ref(false);
const updating = ref(false);
const changed = ref(false);
const declarable = computed(() => check.value === null || (check.value.valid && !check.value.newer && check.value.ignored.length === 0));
const missing = computed(() => undeclared(check.value?.blueprint ?? null, envs.env(props.proto)));
const figures = computed(() => blueprintFigures(check.value?.blueprint ?? null, envs.env(props.proto)));
// The Pulsars whose model, turns, duration or right to modify an export leaves out: their default at an installation.
const unexported = computed(() =>
  (blueprint.value?.unexported ?? [])
    .map((entry) => `${entry.pulsar} (${entry.settings.map((setting) => t(`blueprint.unexportedSettings.${setting}`)).join(", ")})`)
    .join(", "),
);

async function load() {
  changed.value = false;
  await store.load(props.proto);
}

function ask(what: "export" | "update") {
  changed.value = false;
  if (what === "export") exporting.value = true;
  else updating.value = true;
}

async function confirm() {
  const outcome = await store.exportBlueprint(props.proto);
  if (outcome === "succeeded") exporting.value = false;
  else if (outcome === "changed") changed.value = true;
}

async function update() {
  const outcome = await store.declare(props.proto, null);
  if (outcome === "succeeded") updating.value = false;
  else if (outcome === "changed") changed.value = true;
}
</script>

<template>
  <SideCard :id="`${id}-blueprint`" :title="t('blueprint.title')">
    <template v-if="check" #aside>
      <Badge :variant="check.valid ? 'ok' : 'destructive'">{{ check.valid ? t("blueprint.valid") : t("blueprint.invalid") }}</Badge>
    </template>
    <span class="eq-mono text-faint">nebula.blueprint.yml</span>
    <p class="m-0 text-[13px] leading-normal text-mute">{{ t("blueprint.cardDescription", { proto }) }}</p>

    <p v-if="store.error(proto)" class="m-0 text-sm text-bad" role="alert">{{ store.error(proto) }}</p>
    <Skeleton v-else-if="!blueprint" class="h-10 w-full" />
    <p v-else-if="!check" class="m-0 text-[13px] text-mute">{{ t("blueprint.none") }}</p>
    <template v-else>
      <dl class="m-0 grid gap-1.5 text-[13px]">
        <div class="flex justify-between gap-3">
          <dt class="text-mute">{{ t("blueprint.declared") }}</dt>
          <dd class="eq-mono m-0">{{ figures.declared }}</dd>
        </div>
        <div class="flex justify-between gap-3">
          <dt class="text-mute">{{ t("blueprint.notDeclared") }}</dt>
          <dd class="eq-mono m-0" :class="figures.undeclared > 0 ? 'text-warn' : ''">{{ figures.undeclared }}</dd>
        </div>
      </dl>
      <p v-if="check.newer" class="m-0 flex items-start gap-2 text-[13px] text-warn" role="status">
        <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{ t("blueprint.newer", { version: check.version }) }}
      </p>
      <ul v-if="check.errors.length" class="m-0 grid list-none gap-1 p-0 text-[13px] text-bad" role="alert">
        <li v-for="(error, index) in check.errors" :key="index" class="wrap-anywhere">
          {{ error.line === null ? error.message : t("blueprint.errorLine", { line: error.line, message: error.message }) }}
        </li>
      </ul>
      <p v-if="check.ignored.length" class="m-0 text-[13px] wrap-anywhere text-mute">
        {{ t("blueprint.ignored", { keys: check.ignored.map((ignored) => ignored.key).join(", ") }) }}
      </p>
    </template>
    <p v-if="unexported" class="m-0 text-[13px] wrap-anywhere text-mute" role="note">{{ t("blueprint.unexported", { pulsars: unexported }) }}</p>

    <div class="flex flex-col gap-2">
      <Button class="max-md:h-11" :disabled="!blueprint || busy" @click="ask('export')"><FileOutput />{{ t("blueprint.export") }}</Button>
      <Button variant="outline" class="max-md:h-11" :disabled="!blueprint || !envs.env(proto) || !declarable || busy" @click="ask('update')">
        <ListPlus />{{ t("blueprint.update") }}
      </Button>
    </div>

    <ConfirmDialog
      v-model:open="exporting"
      :title="t('blueprint.exportTitle', { proto })"
      :description="t('blueprint.exportDescription', { proto })"
      :confirm="t('blueprint.exportConfirm')"
      :busy="busy"
      @confirm="confirm"
    >
      <template #icon><FileOutput /></template>
      <p v-if="check" class="flex items-start gap-2 text-sm text-warn">
        <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{ t("blueprint.exportReplaces") }}
      </p>
      <p v-if="unexported" class="text-sm wrap-anywhere text-mute">{{ t("blueprint.unexported", { pulsars: unexported }) }}</p>
      <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-bad" role="alert">
        <TriangleAlert class="size-4" aria-hidden="true" />
        {{ t("blueprint.changed") }}
        <Button type="button" variant="outline" size="sm" @click="load"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
      </div>
    </ConfirmDialog>

    <ConfirmDialog
      v-model:open="updating"
      :title="t('blueprint.updateTitle', { proto })"
      :description="t('blueprint.updateDescription')"
      :confirm="t('blueprint.updateConfirm')"
      :busy="busy"
      @confirm="update"
    >
      <template #icon><ListPlus /></template>
      <p v-if="missing.length" class="font-mono text-sm wrap-anywhere">{{ t("blueprint.updateNames", { names: missing.join(", ") }) }}</p>
      <p v-else class="text-sm text-mute">{{ t("blueprint.updateNothing") }}</p>
      <p v-if="check && missing.length" class="flex items-start gap-2 text-sm text-warn">
        <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{ t("blueprint.rewrites") }}
      </p>
      <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-bad" role="alert">
        <TriangleAlert class="size-4" aria-hidden="true" />
        {{ t("blueprint.changed") }}
        <Button type="button" variant="outline" size="sm" @click="load"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
      </div>
    </ConfirmDialog>
  </SideCard>
</template>
