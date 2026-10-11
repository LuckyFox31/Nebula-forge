<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { CalendarClock, ShieldAlert } from "@lucide/vue";
import type { BlueprintPulsar } from "../../../shared/blueprint";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { ICONS } from "@/lib/icons";
import { scheduleInWords } from "@/lib/schedule-words";
import { useSessionStore } from "@/stores/session";

// What a Blueprint declares that acts on its own (spec #174): its Pulsars, each shown whole (kind, Planning in words in
// the time zone of this Nebula, its command or its prompt) with a box to enable it, the others created paused; and its
// request for a Privileged Proto with its reason, which the installation only makes, never grants (ADR 0030).
defineProps<{
  /** The Pulsars of the Blueprint; null hides their card. */
  pulsars: BlueprintPulsar[] | null;
  /** The request for a Privileged Proto of the Blueprint; null hides its card. */
  privileged: { reason: string } | null;
}>();
const enabled = defineModel<string[]>("enabled", { required: true });

const { t } = useI18n();
const session = useSessionStore();

function toggle(name: string, on: boolean | "indeterminate") {
  const others = enabled.value.filter((each) => each !== name);
  enabled.value = on === true ? [...others, name] : others;
}
</script>

<template>
  <Card v-if="pulsars && pulsars.length" class="card-elevated">
    <CardHeader>
      <CardTitle class="flex items-center gap-2">
        <component :is="ICONS.pulsar" class="size-5 shrink-0" aria-hidden="true" />
        {{ t("repositories.pulsars") }}
      </CardTitle>
      <CardDescription>{{ t("repositories.pulsarsDescription") }}</CardDescription>
    </CardHeader>
    <CardContent>
      <ul class="grid gap-4">
        <li v-for="pulsar in pulsars" :key="pulsar.name" class="grid gap-2 rounded-md border p-3">
          <div class="flex flex-wrap items-center gap-2">
            <span class="font-mono text-sm font-medium break-all">{{ pulsar.name }}</span>
            <Badge variant="secondary">{{ t(`pulsars.kinds.${pulsar.kind}`) }}</Badge>
          </div>
          <p class="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
            <CalendarClock class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span class="font-medium">{{ scheduleInWords(pulsar.schedule) ?? t("planning.modes.advanced") }}</span>
            <code class="text-xs wrap-anywhere text-muted-foreground">{{ pulsar.schedule }}</code>
          </p>
          <p v-if="session.timezone" class="text-xs text-muted-foreground">{{ t("repositories.pulsarZone", { zone: session.timezone }) }}</p>
          <p class="text-xs text-muted-foreground">{{ pulsar.kind === "claude" ? t("repositories.pulsarPrompt") : t("repositories.pulsarCommand") }}</p>
          <pre class="overflow-x-auto rounded-md border bg-muted/50 p-3 font-mono text-xs wrap-anywhere whitespace-pre-wrap">{{ pulsar.kind === "claude" ? pulsar.prompt : pulsar.command }}</pre>
          <div class="flex items-center gap-2">
            <Checkbox :id="`pulsar-${pulsar.name}`" :model-value="enabled.includes(pulsar.name)" @update:model-value="(on) => toggle(pulsar.name, on)" />
            <Label :for="`pulsar-${pulsar.name}`" class="font-normal">{{ t("repositories.enablePulsar") }}</Label>
          </div>
        </li>
      </ul>
    </CardContent>
  </Card>

  <Card v-if="privileged" class="border-warning/40 bg-warning/5">
    <CardHeader>
      <CardTitle class="flex items-center gap-2">
        <ShieldAlert class="size-5 shrink-0 text-warning" aria-hidden="true" />
        {{ t("repositories.privileged") }}
      </CardTitle>
      <CardDescription>{{ t("repositories.privilegedDescription") }}</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-1">
      <p class="text-xs text-muted-foreground">{{ t("repositories.privilegedReason") }}</p>
      <p class="text-sm wrap-anywhere">{{ privileged.reason }}</p>
    </CardContent>
  </Card>
</template>
