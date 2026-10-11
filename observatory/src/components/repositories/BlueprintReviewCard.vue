<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { ExternalLink, TriangleAlert } from "@lucide/vue";
import type { BlueprintCheck } from "../../../shared/blueprint";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";

// The Blueprint of a repository on its review screen (ADR 0033): whether it is valid, what it declares, its errors with
// their lines, the keys it ignores and a newer version, all told. Invalid, the Proto can only be installed bare; valid, it
// can be all the same. The cards of what it declares (variables, tokens, Previews, Pulsars…) follow it on the screen.
const props = defineProps<{
  /** The Blueprint as --plan read it, or that of the Proto to run a step again; null without one. */
  blueprint: { path: string; url: string | null; check: BlueprintCheck } | null;
}>();
const bare = defineModel<boolean>("bare", { required: true });

const { t } = useI18n();
const check = computed(() => props.blueprint?.check ?? null);
</script>

<template>
  <Card class="card-elevated">
    <CardHeader>
      <CardTitle class="flex flex-wrap items-center gap-2">
        {{ t("blueprint.title") }}
        <Badge v-if="check?.valid" variant="outline" class="border-success/40 text-success">{{ t("blueprint.valid") }}</Badge>
        <Badge v-else-if="check" variant="outline" class="border-destructive/40 text-destructive">{{ t("blueprint.invalid") }}</Badge>
      </CardTitle>
      <CardDescription>{{ t("repositories.blueprintDescription") }}</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-3 text-sm">
      <p v-if="!blueprint" class="text-muted-foreground">{{ t("repositories.noBlueprint") }}</p>
      <template v-else-if="check">
        <a v-if="blueprint.url" :href="blueprint.url" target="_blank" rel="noopener noreferrer" class="inline-flex w-fit items-center gap-1.5 text-primary underline-offset-4 hover:underline">
          <ExternalLink class="size-4" aria-hidden="true" />
          {{ t("repositories.blueprintLink", { path: blueprint.path }) }}
        </a>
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
        <p v-if="check.ignored.length" class="flex items-start gap-2 text-warning wrap-anywhere">
          <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{ t("blueprint.ignored", { keys: check.ignored.map((ignored) => ignored.key).join(", ") }) }}
        </p>
        <template v-if="!check.valid">
          <p class="font-medium text-destructive">{{ t("repositories.blueprintInvalid") }}</p>
          <ul class="grid gap-1 text-destructive" role="alert">
            <li v-for="(error, index) in check.errors" :key="index" class="wrap-anywhere">
              {{ error.line === null ? error.message : t("blueprint.errorLine", { line: error.line, message: error.message }) }}
            </li>
          </ul>
        </template>
        <div class="flex items-start gap-3 rounded-md p-2 hover:bg-muted/50">
          <Checkbox id="install-bare" class="mt-0.5" :disabled="!check.valid" :model-value="bare || !check.valid" @update:model-value="(on) => (bare = on === true)" />
          <Label for="install-bare" class="grid gap-0.5 font-normal">
            <span class="font-medium">{{ t("repositories.installBare") }}</span>
            <span class="text-xs text-muted-foreground">{{ t("repositories.installBareHint") }}</span>
          </Label>
        </div>
      </template>
    </CardContent>
  </Card>
</template>
