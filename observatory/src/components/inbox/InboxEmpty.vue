<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { CircleCheck } from "@lucide/vue";

// An empty Inbox, said plainly: nothing waits on the owner, and what would show here if it did.
// compact on the overview, a line; on the page of the Inbox, with what it watches.
defineProps<{ compact?: boolean }>();
const { t } = useI18n();
</script>

<template>
  <div class="flex items-start gap-[18px] border-y border-line py-3.5" role="status">
    <span class="grid size-10 shrink-0 place-items-center rounded-lg bg-raise-2 text-ok" aria-hidden="true">
      <CircleCheck class="size-[18px]" stroke-width="1.75" />
    </span>
    <span class="flex min-w-0 flex-col gap-1 self-center">
      <span class="text-[15px] leading-snug font-semibold">{{ t("inbox.empty") }}</span>
      <span v-if="!compact" class="text-[13px] leading-snug text-mute">{{ t("inbox.emptyHint") }}</span>
    </span>
  </div>
</template>
