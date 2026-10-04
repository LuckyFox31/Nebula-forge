<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { toast } from "vue-sonner";
import { Copy, MessageSquareText } from "@lucide/vue";
import { NURSERY } from "../../../shared/activity";
import SessionControl from "@/components/SessionControl.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ICONS } from "@/lib/icons";
import { useProtosStore } from "@/stores/protos";

// The Nursery: what it is, how to reach it from the Claude app, and requests to ask it, each copied in
// a tap to paste there. Its session can only be started from here: Nebula never stops it.
const { t } = useI18n();
const protos = useProtosStore();
const EXAMPLES = ["create", "list", "preview", "pulsar"] as const;

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(t("nursery.copied"));
  } catch {
    // The browser may refuse the clipboard: the request stays readable to copy by hand.
  }
}
</script>

<template>
  <Card class="min-w-0 gap-2 card-elevated">
    <CardHeader class="grid gap-1">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <CardTitle class="flex items-center gap-2">
          <component :is="ICONS.nursery" class="size-4 text-muted-foreground" aria-hidden="true" />
          {{ t("nursery.title") }}
        </CardTitle>
        <SessionControl v-if="protos.nursery" :name="NURSERY" :session="protos.nursery.session" :restart-needed="protos.nursery.restartNeeded" />
        <Skeleton v-else class="h-8 w-40" />
      </div>
      <CardDescription>{{ t("nursery.description") }}</CardDescription>
    </CardHeader>
    <CardContent class="grid grid-cols-1 gap-1.5">
      <p class="text-sm" :title="t('nursery.perProto')">{{ t("nursery.how") }}</p>
      <div class="grid grid-cols-1 gap-1">
        <p class="sr-only">{{ t("nursery.examplesTitle") }}</p>
        <ul class="grid grid-cols-1 gap-1 sm:grid-cols-2">
          <li v-for="example in EXAMPLES" :key="example" class="min-w-0">
            <button
              type="button"
              class="group relative flex w-full items-center gap-2 rounded-md border bg-muted/40 px-2.5 py-1.5 text-left text-[13px] transition-colors hover:border-primary/40 hover:bg-accent"
              @click="copy(t(`nursery.examples.${example}`))"
            >
              <MessageSquareText class="size-3.5 shrink-0 text-primary" aria-hidden="true" />
              <span class="sr-only">{{ t("nursery.copy") }}:</span>
              <span class="min-w-0 flex-1 leading-snug" :title="t(`nursery.examples.${example}`)">{{ t(`nursery.examples.${example}`) }}</span>
              <Copy class="absolute top-1/2 right-2 size-3.5 -translate-y-1/2 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" aria-hidden="true" />
            </button>
          </li>
        </ul>
      </div>
    </CardContent>
  </Card>
</template>
