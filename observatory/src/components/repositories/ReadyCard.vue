<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ArrowRight, ExternalLink } from "@lucide/vue";
import type { Repository } from "../../../shared/repositories";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { repositoryKind, reviewRoute, stoppedStep } from "@/lib/repository-kinds";

// A repository ready on the page of the repositories (spec #195), in the section "Ready to install": installable, with
// its review a click away, or a Proto whose installation stopped at a step, with that step and a button to take it up.
// Only what GitHub and Nebula already say of it: its name, private or not, its description; never a summary of its
// Blueprint, which only the review reads (ADR 0033).
const props = defineProps<{ repository: Repository; /** Whether its account is told: several are listed. */ showAccount?: boolean }>();

const { t } = useI18n();
const incomplete = computed(() => repositoryKind(props.repository) === "incomplete");
const stopped = computed(() => (props.repository.install ? stoppedStep(props.repository.install.steps) : null));
const failed = computed(() => props.repository.install?.steps.some((step) => step.status === "failed") ?? false);
</script>

<template>
  <article
    class="flex min-w-0 flex-col gap-3.5 rounded-card bg-raise p-5"
    :class="incomplete ? 'shadow-[inset_0_0_0_1px_var(--warn)]' : 'shadow-[inset_0_0_0_1px_var(--line)]'"
    :aria-labelledby="`ready-${repository.account}-${repository.name}`"
  >
    <div class="flex flex-wrap items-center gap-2.5">
      <h3 :id="`ready-${repository.account}-${repository.name}`" class="m-0 font-display text-xl leading-none font-semibold break-all">{{ repository.name }}</h3>
      <Badge v-if="repository.private" variant="outline">{{ t("repositories.private") }}</Badge>
      <Badge :variant="incomplete ? 'warn' : 'ok'" class="ml-auto">{{ t(`repositories.statuses.${incomplete ? "incomplete" : "installable"}`) }}</Badge>
    </div>
    <p v-if="showAccount" class="eq-mono m-0 text-[13px] break-all text-faint">{{ repository.account }}</p>
    <p v-if="repository.description" class="m-0 text-sm text-mute">{{ repository.description }}</p>
    <p v-if="incomplete" class="m-0 text-[13px] text-warn">
      {{ failed && stopped ? t("repositories.failedStep", { step: t(`repositories.stepNames.${stopped}`) }) : t("repositories.stoppedInstall") }}
    </p>
    <div class="mt-auto flex gap-2">
      <Button class="flex-1" as-child>
        <RouterLink :to="reviewRoute(repository)">
          <template v-if="incomplete">{{ t("repositories.resume") }}</template>
          <template v-else>{{ t("repositories.review") }}<ArrowRight /></template>
          <span class="sr-only">: {{ repository.name }}</span>
        </RouterLink>
      </Button>
      <Button v-if="!incomplete" variant="outline" as-child>
        <a :href="repository.url" target="_blank" rel="noopener noreferrer" :aria-label="t('repositories.githubOf', { name: repository.name })">
          {{ t("repositories.github") }}<ExternalLink />
        </a>
      </Button>
    </div>
  </article>
</template>
