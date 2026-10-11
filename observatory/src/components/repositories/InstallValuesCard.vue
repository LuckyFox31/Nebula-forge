<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { Dices } from "@lucide/vue";
import type { BlueprintVariable } from "../../../shared/blueprint";
import type { PlanToken } from "../../../shared/repositories";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ICONS } from "@/lib/icons";

// The values an installation asks for (spec #174): the variables of the Blueprint, written in the .env of the Proto (each
// to provide asked, each default shown and changeable, each generated announced), and the MCP tokens its servers
// reference, kept for the Proto alone (ADR 0022). Typed once: Nebula never keeps them, nor shows them again.
defineProps<{
  /** The variables of the Blueprint; null hides their card. */
  variables: BlueprintVariable[] | null;
  /** The tokens to ask for; null hides their card. */
  tokens: PlanToken[] | null;
  /** Running a step again: the values were never kept, and are asked again. */
  again?: boolean;
}>();
const env = defineModel<Record<string, string>>("env", { required: true });
const tokenValues = defineModel<Record<string, string>>("tokenValues", { required: true });

const { t } = useI18n();

function setVariable(name: string, value: string | number) {
  env.value = { ...env.value, [name]: String(value) };
}

function setToken(name: string, value: string | number) {
  tokenValues.value = { ...tokenValues.value, [name]: String(value) };
}
</script>

<template>
  <Card v-if="variables" class="card-elevated">
    <CardHeader>
      <CardTitle class="flex items-center gap-2">
        <component :is="ICONS.variables" class="size-5 shrink-0" aria-hidden="true" />
        {{ t("repositories.variables") }}
      </CardTitle>
      <CardDescription>{{ again ? t("repositories.valuesAgain") : t("repositories.variablesDescription") }}</CardDescription>
    </CardHeader>
    <CardContent>
      <p v-if="variables.length === 0" class="text-sm text-muted-foreground">{{ t("repositories.noVariables") }}</p>
      <ul v-else class="grid gap-4">
        <li v-for="variable in variables" :key="variable.name" class="grid gap-1.5">
          <Label :for="variable.mode === 'generate' ? undefined : `variable-${variable.name}`" class="flex flex-wrap items-center gap-2">
            <span class="font-mono text-sm break-all">{{ variable.name }}</span>
            <Badge variant="outline" class="font-normal">{{ t(`repositories.variableModes.${variable.mode}`) }}</Badge>
          </Label>
          <p v-if="variable.description" class="text-xs whitespace-pre-line text-muted-foreground">{{ variable.description.trim() }}</p>
          <p v-if="variable.mode === 'generate'" class="flex items-center gap-2 text-sm text-muted-foreground">
            <Dices class="size-4 shrink-0" aria-hidden="true" />{{ t("repositories.generated") }}
          </p>
          <Input
            v-else
            :id="`variable-${variable.name}`"
            :model-value="env[variable.name] ?? ''"
            :type="variable.mode === 'provide' ? 'password' : 'text'"
            autocomplete="off"
            spellcheck="false"
            class="font-mono sm:max-w-md"
            :aria-required="variable.mode === 'provide'"
            @update:model-value="(value) => setVariable(variable.name, value)"
          />
        </li>
      </ul>
    </CardContent>
  </Card>

  <Card v-if="tokens && tokens.length" class="card-elevated">
    <CardHeader>
      <CardTitle class="flex items-center gap-2">
        <component :is="ICONS.mcp" class="size-5 shrink-0" aria-hidden="true" />
        {{ t("repositories.mcpTokens") }}
      </CardTitle>
      <CardDescription>{{ again ? t("repositories.valuesAgain") : t("repositories.mcpTokensDescription") }}</CardDescription>
    </CardHeader>
    <CardContent>
      <ul class="grid gap-4">
        <li v-for="token in tokens" :key="token.name" class="grid gap-1.5">
          <Label :for="`token-${token.name}`" class="font-mono text-sm break-all">{{ token.name }}</Label>
          <p v-if="token.description" class="text-xs whitespace-pre-line text-muted-foreground">{{ token.description.trim() }}</p>
          <p v-if="token.servers.length === 0" class="text-xs text-warning">{{ t("repositories.tokenUnreferenced") }}</p>
          <template v-else>
            <p class="text-xs text-muted-foreground">{{ t("repositories.tokenServers", { servers: token.servers.join(", ") }) }}</p>
            <p v-if="token.global" class="text-xs text-muted-foreground">{{ t("repositories.tokenGlobal") }}</p>
            <Input
              :id="`token-${token.name}`"
              :model-value="tokenValues[token.name] ?? ''"
              type="password"
              autocomplete="off"
              spellcheck="false"
              class="font-mono sm:max-w-md"
              @update:model-value="(value) => setToken(token.name, value)"
            />
          </template>
        </li>
      </ul>
    </CardContent>
  </Card>
</template>
