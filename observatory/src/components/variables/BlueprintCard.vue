<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { FileOutput, RefreshCw, TriangleAlert } from "@lucide/vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useActionsStore } from "@/stores/actions";
import { useBlueprintStore } from "@/stores/blueprint";

// The Blueprint of a Proto (ADR 0033), its nebula.blueprint.yml: whether it is valid, what it declares, its errors with
// their lines and the keys it ignores. Export writes it from the state of the Proto, never a value, never committed: its
// author reads it, then commits it.
const props = defineProps<{ proto: string }>();

const { t } = useI18n();
const store = useBlueprintStore();
const actions = useActionsStore();
const blueprint = computed(() => store.blueprint(props.proto));
const check = computed(() => blueprint.value?.check ?? null);
const busy = computed(() => actions.running(props.proto));
const exporting = ref(false);
const changed = ref(false);

async function load() {
  changed.value = false;
  await store.load(props.proto);
}

function ask() {
  changed.value = false;
  exporting.value = true;
}

async function confirm() {
  const outcome = await store.exportBlueprint(props.proto);
  if (outcome === "succeeded") exporting.value = false;
  else if (outcome === "changed") changed.value = true;
}

onMounted(load);
watch(() => props.proto, load);
</script>

<template>
  <Card class="gap-2 py-4 card-elevated">
    <CardHeader class="flex flex-wrap items-start justify-between gap-2">
      <div class="grid min-w-0 gap-1">
        <CardTitle class="flex flex-wrap items-center gap-2">
          {{ t("blueprint.title") }}
          <Badge v-if="check?.valid" variant="outline" class="border-success/40 text-success">{{ t("blueprint.valid") }}</Badge>
          <Badge v-else-if="check" variant="outline" class="border-destructive/40 text-destructive">{{ t("blueprint.invalid") }}</Badge>
        </CardTitle>
        <CardDescription>{{ t("blueprint.description") }}</CardDescription>
      </div>
      <Button variant="outline" size="sm" :disabled="!blueprint || busy" @click="ask"><FileOutput />{{ t("blueprint.export") }}</Button>
    </CardHeader>
    <CardContent class="grid gap-2 text-sm">
      <p v-if="store.error(proto)" class="text-destructive" role="alert">{{ store.error(proto) }}</p>
      <Skeleton v-else-if="!blueprint" class="h-10 w-full" />
      <p v-else-if="!check" class="text-muted-foreground">{{ t("blueprint.none") }}</p>
      <template v-else>
        <p class="break-all font-mono text-xs text-muted-foreground">{{ blueprint.path }}</p>
        <p v-if="check.blueprint">
          {{
            t("blueprint.summary", {
              variables: check.blueprint.env.length,
              tokens: check.blueprint.mcp_tokens.length,
              previews: check.blueprint.previews.length,
              pulsars: check.blueprint.pulsars.length,
            })
          }}
        </p>
        <p v-if="check.newer" class="flex items-start gap-2 text-warning" role="status">
          <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{ t("blueprint.newer", { version: check.version }) }}
        </p>
        <ul v-if="check.errors.length" class="grid gap-1 text-destructive" role="alert">
          <li v-for="(error, index) in check.errors" :key="index" class="wrap-anywhere">
            {{ error.line === null ? error.message : t("blueprint.errorLine", { line: error.line, message: error.message }) }}
          </li>
        </ul>
        <p v-if="check.ignored.length" class="wrap-anywhere text-muted-foreground">
          {{ t("blueprint.ignored", { keys: check.ignored.map((ignored) => ignored.key).join(", ") }) }}
        </p>
      </template>
    </CardContent>

    <ConfirmDialog
      v-model:open="exporting"
      :title="t('blueprint.exportTitle', { proto })"
      :description="t('blueprint.exportDescription', { proto })"
      :confirm="t('blueprint.exportConfirm')"
      :busy="busy"
      @confirm="confirm"
    >
      <template #icon><FileOutput /></template>
      <p v-if="check" class="flex items-start gap-2 text-sm text-warning">
        <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{ t("blueprint.exportReplaces") }}
      </p>
      <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-destructive" role="alert">
        <TriangleAlert class="size-4" aria-hidden="true" />
        {{ t("blueprint.changed") }}
        <Button type="button" variant="outline" size="sm" @click="load"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
      </div>
    </ConfirmDialog>
  </Card>
</template>
