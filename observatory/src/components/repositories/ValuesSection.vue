<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { BlueprintVariable } from "../../../shared/blueprint";
import type { PlanToken } from "../../../shared/repositories";
import ReviewSection from "@/components/repositories/ReviewSection.vue";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

// Section 02 of the review screen (spec #195): the values an installation asks for, one row each: the variables of the
// Blueprint, written in the .env of the Proto (each to provide asked, each default shown and changeable, each generated
// announced), then the MCP tokens its servers reference, kept for the Proto alone (ADR 0022). Typed once: Nebula never
// keeps them, nor writes them in Activity; running a step that takes them again asks for them again (again).
const props = defineProps<{
  /** The name of the Proto to be. */
  name: string;
  /** The variables of the Blueprint; null when none is read (installed bare). */
  variables: BlueprintVariable[] | null;
  /** The tokens to ask for; null for none. */
  tokens: PlanToken[] | null;
  again?: boolean;
  /** Every value was written by the installation: nothing is asked, and Nebula kept none. */
  written?: boolean;
  locked?: boolean;
}>();
const env = defineModel<Record<string, string>>("env", { required: true });
const tokenValues = defineModel<Record<string, string>>("tokenValues", { required: true });

const { t } = useI18n();
const rows = computed(() => (props.variables?.length ?? 0) + (props.tokens?.length ?? 0));

/** The colour of the chip of a variable, by how it gets its value. */
const MODE: Record<BlueprintVariable["mode"], "warn" | "highlight" | "outline"> = { provide: "warn", generate: "highlight", default: "outline" };

function setVariable(name: string, value: string | number) {
  env.value = { ...env.value, [name]: String(value) };
}

function setToken(name: string, value: string | number) {
  tokenValues.value = { ...tokenValues.value, [name]: String(value) };
}
</script>

<template>
  <ReviewSection :index="2" :title="t('repositories.sections.values')" id="review-values" :locked="locked">
    <template #meta>{{ t("repositories.valuesMeta") }}</template>
    <p v-if="again" class="text-sm text-mute">{{ t("repositories.valuesAgain") }}</p>
    <p v-if="written" class="text-sm text-mute">{{ t("repositories.valuesWritten") }}</p>
    <p v-else-if="rows === 0" class="text-sm text-mute">{{ t("repositories.noValues") }}</p>
    <ul v-if="!written && rows > 0" class="flex flex-col">
      <li
        v-for="variable in variables ?? []"
        :key="`variable-${variable.name}`"
        class="grid gap-x-6 gap-y-2 border-t border-line py-3.5 first:border-t-0 md:grid-cols-[minmax(0,220px)_minmax(0,1fr)]"
      >
        <span class="flex flex-col items-start gap-1.5">
          <label v-if="variable.mode !== 'generate'" :for="`variable-${variable.name}`" class="eq-mono break-all text-ink">{{ variable.name }}</label>
          <span v-else class="eq-mono break-all">{{ variable.name }}</span>
          <Badge :variant="MODE[variable.mode]">{{ t(`repositories.variableModes.${variable.mode}`) }}</Badge>
        </span>
        <span v-if="variable.mode === 'generate'" class="pt-1 text-[13px] text-mute">{{ t("repositories.generated", { name }) }}</span>
        <span v-else class="flex min-w-0 flex-col gap-1.5">
          <Input
            :id="`variable-${variable.name}`"
            :model-value="env[variable.name] ?? ''"
            :type="variable.mode === 'provide' ? 'password' : 'text'"
            :placeholder="variable.mode === 'provide' ? t('repositories.providePlaceholder') : undefined"
            autocomplete="off"
            spellcheck="false"
            class="font-mono"
            :class="{ 'max-w-40': variable.mode === 'default' && (variable.default ?? '').length < 12 }"
            :aria-required="variable.mode === 'provide'"
            :aria-invalid="variable.mode === 'provide' && !env[variable.name]"
            :aria-describedby="variable.description ? `variable-${variable.name}-description` : undefined"
            @update:model-value="(value) => setVariable(variable.name, value)"
          />
          <span v-if="variable.description" :id="`variable-${variable.name}-description`" class="text-[13px] whitespace-pre-line text-mute">{{ variable.description.trim() }}</span>
        </span>
      </li>
      <li
        v-for="token in tokens ?? []"
        :key="`token-${token.name}`"
        class="grid gap-x-6 gap-y-2 border-t border-line py-3.5 first:border-t-0 md:grid-cols-[minmax(0,220px)_minmax(0,1fr)]"
      >
        <span class="flex flex-col items-start gap-1.5">
          <label v-if="token.servers.length" :for="`token-${token.name}`" class="eq-mono break-all text-ink">{{ token.name }}</label>
          <span v-else class="eq-mono break-all">{{ token.name }}</span>
          <Badge variant="outline" class="h-auto min-h-6 py-1 whitespace-normal">{{ t("repositories.tokenChip", { servers: token.servers.join(", ") || "—" }) }}</Badge>
        </span>
        <span v-if="token.servers.length === 0" class="pt-1 text-[13px] text-warn">{{ t("repositories.tokenUnreferenced") }}</span>
        <span v-else class="flex min-w-0 flex-col gap-1.5">
          <Input
            :id="`token-${token.name}`"
            :model-value="tokenValues[token.name] ?? ''"
            type="password"
            :placeholder="t('repositories.tokenPlaceholder')"
            autocomplete="off"
            spellcheck="false"
            class="font-mono"
            :aria-describedby="`token-${token.name}-description`"
            @update:model-value="(value) => setToken(token.name, value)"
          />
          <span :id="`token-${token.name}-description`" class="text-[13px] whitespace-pre-line text-mute">
            {{ [token.description?.trim(), token.global ? t("repositories.tokenGlobal") : t("repositories.tokenKept", { name })].filter(Boolean).join(" ") }}
          </span>
        </span>
      </li>
    </ul>
  </ReviewSection>
</template>
