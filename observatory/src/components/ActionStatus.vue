<script setup lang="ts">
import { CircleCheck, CircleX, LoaderCircle } from "@lucide/vue";
import type { ActionState } from "@/stores/actions";

// How an action goes: running, then succeeded, or failed with the message of the CLI.
defineProps<{ state: ActionState }>();
</script>

<template>
  <p
    class="flex items-start gap-1.5 text-sm"
    :class="state.status === 'failed' ? 'text-destructive' : 'text-muted-foreground'"
    :role="state.status === 'failed' ? 'alert' : 'status'"
  >
    <LoaderCircle v-if="state.status === 'running'" class="mt-0.5 size-4 shrink-0 animate-spin" aria-hidden="true" />
    <CircleCheck v-else-if="state.status === 'succeeded'" class="mt-0.5 size-4 shrink-0 text-emerald-500" aria-hidden="true" />
    <CircleX v-else class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
    <span class="break-words whitespace-pre-line">{{ state.message }}</span>
  </p>
</template>
