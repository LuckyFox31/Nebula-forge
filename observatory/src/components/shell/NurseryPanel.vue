<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { toast } from "vue-sonner";
import { Sparkles } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { useProtosStore } from "@/stores/protos";

// The Nursery at the foot of the sidebar (ADR 0029): whether its session is live, from the live state of
// the Protos, and a request for a new Proto copied in a click, to paste in the session Nursery of the
// Claude app. Its session is started from the Overview, never from here.
const { t } = useI18n();
const protos = useProtosStore();
const live = computed(() => protos.nursery?.session === "active");
const state = computed(() => {
  const session = protos.nursery?.session;
  if (!session) return null;
  return live.value ? t("shell.nursery.live") : t(`session.${["inactive", "failed", "activating", "deactivating"].includes(session) ? session : "unknown"}`);
});

async function copyRequest() {
  try {
    await navigator.clipboard.writeText(t("nursery.examples.create"));
    toast.success(t("nursery.copied"));
  } catch {
    // The browser may refuse the clipboard: the request stays on the Overview, to copy by hand.
    toast.error(t("shell.nursery.copyFailed"));
  }
}
</script>

<template>
  <section class="flex flex-col gap-3 rounded-[18px] p-4 shadow-[inset_0_0_0_1px_var(--line)]" style="background: var(--nursery)" :aria-label="t('nursery.title')">
    <div class="flex items-center gap-2 font-display text-sm font-semibold">
      <Sparkles class="size-4 text-highlight" stroke-width="1.75" aria-hidden="true" />
      {{ t("nursery.title") }}
      <span
        v-if="state"
        class="ml-auto inline-flex items-center gap-1.5 font-sans text-xs font-medium"
        :class="live ? 'text-ok' : 'text-faint'"
        role="status"
      >
        <span class="size-1.5 rounded-full" :class="live ? 'bg-ok' : 'bg-faint'" aria-hidden="true" />
        {{ state }}
      </span>
    </div>
    <p class="text-[13px] leading-[1.45] text-mute">{{ t("shell.nursery.description") }}</p>
    <Button variant="outline" size="sm" class="justify-center" @click="copyRequest">{{ t("shell.nursery.copy") }}</Button>
  </section>
</template>
