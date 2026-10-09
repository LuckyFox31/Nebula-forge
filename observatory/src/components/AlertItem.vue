<script setup lang="ts">
import type { Component } from "vue";

// One thing that needs the owner, in the same shape wherever it is: an icon in a dot tinted by its nature,
// a title, what it is about, when and where from, and what to do about it, as a visible action beside it
// or, for more, below it.
defineProps<{
  icon: Component;
  tone: "primary" | "warning" | "danger";
}>();

const TONES = {
  primary: { dot: "bg-primary/10 text-primary", border: "border-primary/30" },
  warning: { dot: "bg-warning/15 text-warning", border: "border-warning/40" },
  danger: { dot: "bg-destructive/10 text-destructive", border: "border-destructive/30" },
};
</script>

<template>
  <article class="grid min-w-0 gap-3 rounded-lg border bg-card p-3 sm:p-4" :class="TONES[tone].border">
    <div class="flex min-w-0 flex-col gap-3 sm:flex-row sm:items-center">
      <div class="flex min-w-0 flex-1 items-start gap-3">
        <span class="flex size-9 shrink-0 items-center justify-center rounded-full" :class="TONES[tone].dot" aria-hidden="true">
          <component :is="icon" class="size-4" />
        </span>
        <div class="grid min-w-0 flex-1 gap-1">
          <p class="text-sm font-medium wrap-anywhere"><slot name="title" /></p>
          <slot />
          <p v-if="$slots.meta" class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground"><slot name="meta" /></p>
        </div>
      </div>
      <div v-if="$slots.action" class="flex shrink-0 flex-wrap gap-2 pl-12 sm:pl-0">
        <slot name="action" />
      </div>
    </div>
    <div v-if="$slots.footer" class="grid gap-3 sm:pl-12">
      <slot name="footer" />
    </div>
  </article>
</template>
