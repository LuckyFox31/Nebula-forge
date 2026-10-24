<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ArrowRight, LoaderCircle, RotateCcw } from "@lucide/vue";
import type { InstallStepName } from "../../../shared/repositories";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { runningPlace, type PanelPhase, type PanelStep } from "@/lib/install-panel";

// The panel of an installation, beside its review (spec #195): its phase in a chip (ready, step n / 12, done,
// incomplete), a bar of a cell per step, then each step, pending, running, done, failed or skipped, with what it did or
// why it failed, and "Run again" on a failed one. Under them, the password typed again to install, or to run a failed
// step again; once every step is done, a link to the Proto. Sticky beside the review on a wide screen, under it otherwise.
const props = defineProps<{
  /** The name of the Proto to be. */
  name: string;
  phase: PanelPhase;
  steps: PanelStep[];
  /** Why the installation cannot start yet (a value to provide, a subdomain Nebula would refuse); "" when it can. */
  blocker: string;
  /** Why a failed step cannot run again yet; "" when it can. */
  retryBlocker: string;
  /** What the last request answered as failure: the message of the CLI. */
  failure: string;
}>();
const password = defineModel<string>("password", { required: true });
const emit = defineEmits<{ install: []; retry: [step: InstallStepName] }>();

const { t } = useI18n();

/** The title, the chip and its colour of each phase. */
const head = computed(() => {
  switch (props.phase) {
    case "installing":
      return { title: t("repositories.panel.installing"), chip: t("repositories.panel.step", { n: runningPlace(props.steps), total: props.steps.length }), tone: "highlight" as const };
    case "done":
      return { title: t("repositories.panel.done"), chip: t("repositories.panel.doneChip"), tone: "ok" as const };
    case "failed":
      return { title: t("repositories.panel.failed"), chip: t("repositories.panel.incomplete"), tone: "warn" as const };
    default:
      return { title: t("repositories.panel.plan"), chip: t("repositories.panel.ready"), tone: "highlight" as const };
  }
});

/** The fill of a cell of the bar, and of the dot of a step, by its status. */
const FILL: Record<PanelStep["status"], string> = {
  pending: "bg-sky-empty",
  skipped: "bg-sky-empty",
  done: "bg-ok",
  running: "bg-highlight",
  failed: "bg-bad",
};
const DOT: Record<PanelStep["status"], string> = {
  pending: "shadow-[inset_0_0_0_1.5px_var(--line)]",
  skipped: "shadow-[inset_0_0_0_1.5px_var(--line)]",
  done: "bg-ok",
  running: "bg-highlight install-running",
  failed: "bg-bad",
};

/** What is told under a step: what it did, why it failed or waits, that it runs, or that it is skipped when installed bare. */
function note(step: PanelStep): string | null {
  if (step.status === "running") return t("repositories.stepStatuses.running");
  if (step.bare) return t("repositories.bareSkipped");
  if (step.status === "done") return step.message;
  return step.error;
}

const showForm = computed(() => props.phase === "review" || props.phase === "failed");
</script>

<template>
  <aside
    aria-labelledby="install-panel"
    class="flex min-w-0 flex-col gap-4 rounded-dialog bg-raise p-[22px] shadow-[inset_0_0_0_1px_var(--line)] xl:sticky xl:top-6"
  >
    <div class="flex items-center gap-2.5">
      <h2 id="install-panel" class="m-0 font-display text-xl leading-none font-semibold">{{ head.title }}</h2>
      <Badge :variant="head.tone" class="ml-auto" role="status">{{ head.chip }}</Badge>
    </div>
    <span class="flex gap-[3px]" aria-hidden="true">
      <span v-for="step in steps" :key="step.name" class="h-2 flex-1" :class="FILL[step.status]" />
    </span>
    <ol class="m-0 flex list-none flex-col p-0" :aria-label="t('repositories.panel.steps')">
      <li v-for="step in steps" :key="step.name" class="flex items-start gap-3 py-[7px] text-[13.5px]">
        <i class="mt-[3px] size-3 flex-none" :class="DOT[step.status]" aria-hidden="true" />
        <span class="flex min-w-0 flex-1 flex-col gap-1">
          <span :class="step.status === 'pending' ? 'text-mute' : step.status === 'skipped' ? 'text-faint' : 'text-ink'">
            {{ t(`repositories.stepNames.${step.name}`) }}
            <span class="sr-only">: {{ step.bare ? t("repositories.bareSkipped") : t(`repositories.stepStatuses.${step.status}`) }}</span>
          </span>
          <span
            v-if="note(step)"
            class="text-xs break-words whitespace-pre-line"
            :class="step.status === 'failed' ? 'text-bad' : 'text-faint'"
            :aria-hidden="step.status === 'running' || step.bare ? 'true' : undefined"
          >
            {{ note(step) }}
          </span>
        </span>
        <Button
          v-if="step.status === 'failed'"
          type="button"
          variant="outline"
          size="sm"
          class="h-[30px] px-2.5"
          :disabled="!!retryBlocker || !password"
          @click="emit('retry', step.name)"
        >
          <RotateCcw />
          {{ t("repositories.retry") }}
        </Button>
      </li>
    </ol>

    <p v-if="failure" class="text-[13px] whitespace-pre-line text-bad" role="alert">{{ failure }}</p>

    <form v-if="showForm" class="flex flex-col gap-2.5 border-t border-line pt-3.5" @submit.prevent="phase === 'review' && !blocker && password && emit('install')">
      <label class="eq-label" for="install-password">{{ t("repositories.password") }}</label>
      <Input id="install-password" v-model="password" type="password" autocomplete="current-password" />
      <span class="text-xs leading-normal text-faint">{{ phase === "failed" ? t("repositories.passwordRetryHint") : t("repositories.passwordHint") }}</span>
      <span v-if="phase === 'review' && blocker" role="alert" class="text-[13px] text-bad">{{ blocker }}</span>
      <span v-if="phase === 'failed' && retryBlocker" role="alert" class="text-[13px] text-bad">{{ retryBlocker }}</span>
      <Button v-if="phase === 'review'" type="submit" class="h-12 text-[15px]" :disabled="!password || !!blocker">
        {{ t("repositories.installName", { name }) }}
      </Button>
    </form>
    <p v-if="phase === 'installing'" class="flex items-center gap-2 border-t border-line pt-3.5 text-xs text-faint">
      <LoaderCircle class="size-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" />{{ t("repositories.installingHint") }}
    </p>
    <div v-if="phase === 'done'" class="flex flex-col gap-2.5 border-t border-line pt-3.5">
      <span class="font-display text-lg leading-tight font-semibold">{{ t("repositories.installedTitle", { name }) }}</span>
      <span class="text-[13px] text-mute">{{ t("repositories.installedText") }}</span>
      <Button class="h-11" as-child>
        <RouterLink :to="{ name: 'proto', params: { name } }">{{ t("repositories.openName", { name }) }}<ArrowRight /></RouterLink>
      </Button>
    </div>
  </aside>
</template>

<style scoped>
.install-running {
  animation: install-pulse 0.8s ease-in-out infinite alternate;
}
@keyframes install-pulse {
  from {
    opacity: 0.3;
  }
  to {
    opacity: 1;
  }
}
@media (prefers-reduced-motion: reduce) {
  .install-running {
    animation: none;
  }
}
</style>
