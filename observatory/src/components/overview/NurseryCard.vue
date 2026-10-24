<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { toast } from "vue-sonner";
import { Copy, MessageSquareText } from "@lucide/vue";
import { NURSERY } from "../../../shared/activity";
import SessionControl from "@/components/SessionControl.vue";
import { SectionHeader } from "@/components/equinox";
import { Skeleton } from "@/components/ui/skeleton";
import { useProtosStore } from "@/stores/protos";

// The Nursery at the foot of the overview, a desk in its own enclosure (ADR 0029): the state of its
// session, which can only be started from here (Nebula never stops it), what it is for, and requests it
// accepts, each copied in a tap to paste in the session Nursery of the Claude app. The sidebar shows it
// too, smaller (NurseryPanel), with the first request.
withDefaults(defineProps<{ index?: number }>(), { index: 5 });
const { t } = useI18n();
const protos = useProtosStore();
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
  <section aria-labelledby="overview-nursery" class="flex flex-col gap-3 md:gap-4">
    <SectionHeader :index="index" id="overview-nursery" :title="t('nursery.title')">
      <template #action>
        <SessionControl v-if="protos.nursery" :name="NURSERY" :session="protos.nursery.session" :restart-needed="protos.nursery.restartNeeded" />
        <Skeleton v-else class="h-8 w-40" />
      </template>
    </SectionHeader>
    <p class="m-0 max-w-[720px] text-[15px] leading-normal text-mute">{{ t("nursery.description") }} {{ t("nursery.reach") }}</p>
    <ul role="list" class="m-0 grid list-none grid-cols-1 gap-2 p-0 lg:grid-cols-3">
      <li v-for="example in EXAMPLES" :key="example" class="min-w-0">
        <button
          type="button"
          class="group flex min-h-11 w-full items-center gap-3 rounded-lg bg-raise px-4 py-3 text-left text-sm text-ink shadow-[inset_0_0_0_1px_var(--line)] transition-colors hover:bg-raise-2 focus-visible:outline-2 focus-visible:outline-highlight"
          @click="copy(t(`nursery.examples.${example}`))"
        >
          <MessageSquareText class="size-4 shrink-0 text-highlight" aria-hidden="true" />
          <span class="sr-only">{{ t("nursery.copy") }}:</span>
          <span class="min-w-0 flex-1 leading-snug">{{ t(`nursery.examples.${example}`) }}</span>
          <Copy class="size-4 shrink-0 text-faint transition-colors group-hover:text-ink" aria-hidden="true" />
        </button>
      </li>
    </ul>
  </section>
</template>
