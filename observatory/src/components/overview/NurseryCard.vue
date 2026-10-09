<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { toast } from "vue-sonner";
import { Ban, Check, Copy, MessageSquareText, Smartphone } from "@lucide/vue";
import { NURSERY } from "../../../shared/activity";
import SessionControl from "@/components/SessionControl.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ICONS } from "@/lib/icons";
import { useProtosStore } from "@/stores/protos";

// The Nursery, a desk in its own enclosure (ADR 0029): what it does, what it never does and where that is
// done instead, where to find it in the Claude app, and requests it accepts, each copied in a tap to paste
// there. Its session can only be started from here: Nebula never stops it.
const { t } = useI18n();
const protos = useProtosStore();
const DOES = ["create", "list", "privileged"] as const;
const EXAMPLES = ["create", "list", "privileged"] as const;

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
  <Card class="min-w-0 gap-4 card-elevated">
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
    <CardContent class="grid gap-4">
      <div class="grid gap-4 md:grid-cols-2">
        <section class="grid content-start gap-2">
          <h3 class="text-sm font-medium">{{ t("nursery.doesTitle") }}</h3>
          <ul class="grid gap-1.5 text-sm">
            <li v-for="item in DOES" :key="item" class="flex items-start gap-2">
              <Check class="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" />
              <span class="min-w-0">{{ t(`nursery.does.${item}`) }}</span>
            </li>
          </ul>
        </section>
        <div class="grid content-start gap-4">
          <section class="grid gap-2">
            <h3 class="text-sm font-medium">{{ t("nursery.doesNotTitle") }}</h3>
            <p class="flex items-start gap-2 text-sm text-muted-foreground">
              <Ban class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <span class="min-w-0">{{ t("nursery.doesNot") }}</span>
            </p>
          </section>
          <section class="grid gap-2">
            <h3 class="text-sm font-medium">{{ t("nursery.reachTitle") }}</h3>
            <p class="flex items-start gap-2 text-sm text-muted-foreground">
              <Smartphone class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <span class="min-w-0">{{ t("nursery.reach") }}</span>
            </p>
          </section>
        </div>
      </div>
      <section class="grid gap-2 border-t pt-4">
        <h3 class="text-sm font-medium">{{ t("nursery.examplesTitle") }}</h3>
        <ul class="grid grid-cols-1 gap-1.5">
          <li v-for="example in EXAMPLES" :key="example" class="min-w-0">
            <button
              type="button"
              class="group flex min-h-11 w-full items-center gap-2 rounded-md border bg-muted/40 px-3 py-2 text-left text-sm transition-colors hover:border-primary/40 hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
              @click="copy(t(`nursery.examples.${example}`))"
            >
              <MessageSquareText class="size-4 shrink-0 text-primary" aria-hidden="true" />
              <span class="sr-only">{{ t("nursery.copy") }}:</span>
              <span class="min-w-0 flex-1 leading-snug">{{ t(`nursery.examples.${example}`) }}</span>
              <Copy class="size-4 shrink-0 text-muted-foreground transition-colors group-hover:text-foreground" aria-hidden="true" />
            </button>
          </li>
        </ul>
      </section>
    </CardContent>
  </Card>
</template>
