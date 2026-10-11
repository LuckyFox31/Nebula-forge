<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { ArrowLeft, CircleCheck, CircleX, Clock, Download, ExternalLink, LoaderCircle, RotateCcw, TriangleAlert } from "@lucide/vue";
import type { ProtoBlueprint } from "../../shared/blueprint";
import { mcpPath, type McpConfig } from "../../shared/mcp";
import { SECRET_STEPS, type InstallPlan, type InstallResult, type InstallSelection, type InstallStepName, type PlanToken, type Repository } from "../../shared/repositories";
import BlueprintReviewCard from "@/components/repositories/BlueprintReviewCard.vue";
import InstallPulsarsCard from "@/components/repositories/InstallPulsarsCard.vue";
import InstallSettingsCard from "@/components/repositories/InstallSettingsCard.vue";
import InstallValuesCard from "@/components/repositories/InstallValuesCard.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { ICONS } from "@/lib/icons";
import {
  initialEnv,
  initialPreviews,
  missingTokens,
  missingVariables,
  selectedEnv,
  selectedMemory,
  selectedPreviews,
  selectedTokens,
  type MemoryMode,
  type PreviewChoice,
} from "@/lib/install";

// The review screen of a repository before it becomes a Proto (spec #174): its Blueprint checked (invalid, it can only be
// installed bare), the values it asks for (variables, MCP tokens), the hooks and plugins of its Claude settings as
// warnings, a link to its CLAUDE.md, its MCP servers to tick (none by default), its Skills. Installed once the password is
// typed again, then the result of each step, a failed one run again from here. A Proto whose installation is incomplete
// opens on its result. The values are sent once, never kept: a step that takes them, run again, asks for them again, from
// the plan read here or else from the Blueprint and the MCP servers of the Proto created. The cards of what a Blueprint
// declares follow its own card, each reading the plan and writing its key of the selection.
const { t } = useI18n();
const route = useRoute();
const name = computed(() => String(route.params.repository));
const plan = ref<InstallPlan | null>(null);
const result = ref<InstallResult | null>(null);
const error = ref("");
const failure = ref("");
const busy = ref(false);
const password = ref("");
const selection = ref<InstallSelection>({ mcp_servers: [], blueprint: true, env: {}, mcp_tokens: {}, memory_max: true, previews: true, pulsars: [] });
/** Installed bare: its Blueprint is not read; always so when it is invalid. */
const bare = ref(false);
const env = ref<Record<string, string>>({});
const tokenValues = ref<Record<string, string>>({});
/** The Previews of the Blueprint as ticked, on their subdomains, and its ceiling of memory accepted, changed or refused. */
const previewChoices = ref<PreviewChoice[]>([]);
const memoryMode = ref<MemoryMode>("accept");
const memorySize = ref("");
/** Whether a subdomain or the ceiling would be refused, or is being checked: the installation waits. */
const settingsBlocked = ref(false);
/** Whether the plan read here was installed from here: else a step is run again from what the Proto created holds. */
const installedHere = ref(false);
/** The Blueprint and the missing tokens of the Proto created, to run a step that takes values again; null until read. */
const retrySource = ref<{ check: ProtoBlueprint["check"]; path: string; tokens: PlanToken[] } | null>(null);

const planBlueprint = computed(() => plan.value?.blueprint ?? null);
const planBare = computed(() => bare.value || (planBlueprint.value !== null && !planBlueprint.value.check.valid));
/** The variables the review asks for: none when installed bare or without a Blueprint. */
const planVariables = computed(() => (planBare.value ? null : (planBlueprint.value?.check.blueprint?.env ?? null)));
const planMissing = computed(() => missingVariables(planVariables.value ?? [], env.value));
/** What the Blueprint declares that acts on its own: none when installed bare. */
const planPulsars = computed(() => (planBare.value ? null : (planBlueprint.value?.check.blueprint?.pulsars ?? null)));
const planPrivileged = computed(() => (planBare.value ? null : (planBlueprint.value?.check.blueprint?.privileged ?? null)));

/** The steps that take values the CLI never kept, still to run. */
const pendingSecret = computed(() =>
  result.value && !result.value.complete ? result.value.steps.filter((step) => SECRET_STEPS.includes(step.name) && step.status !== "done").map((step) => step.name) : [],
);
const retryCheck = computed(() => (installedHere.value ? (planBlueprint.value?.check ?? null) : (retrySource.value?.check ?? null)));
const retryBlueprint = computed(() => {
  if (installedHere.value) return planBlueprint.value;
  return retrySource.value?.check ? { path: retrySource.value.path, url: null, check: retrySource.value.check } : null;
});
const retryBare = computed(() => bare.value || (retryCheck.value !== null && !retryCheck.value.valid));
const retryVariables = computed(() => (pendingSecret.value.includes("env") && !retryBare.value ? (retryCheck.value?.blueprint?.env ?? null) : null));
const retryTokens = computed(() => {
  if (!pendingSecret.value.includes("mcp-tokens")) return null;
  return installedHere.value ? (plan.value?.mcp_tokens ?? []) : (retrySource.value?.tokens ?? []);
});
const retryMissing = computed(() => missingVariables(retryVariables.value ?? [], env.value));
/** Whether the steps of the ceiling or of the Previews are still to run, after an installation made here: their card
 * shows again, a subdomain changeable before they run again. */
const retrySettings = computed(
  () =>
    installedHere.value &&
    !planBare.value &&
    !!result.value &&
    !result.value.complete &&
    result.value.steps.some((step) => (step.name === "previews" || step.name === "memory-limit") && step.status !== "done"),
);
const settingsWait = computed(() => !planBare.value && settingsBlocked.value);
const warnings = computed(() => (plan.value ? plan.value.hooks.length + plan.value.plugins.length + plan.value.marketplaces.length : 0));

function toggleServer(server: string, on: boolean | "indeterminate") {
  const others = selection.value.mcp_servers.filter((each) => each !== server);
  selection.value = { ...selection.value, mcp_servers: on === true ? [...others, server] : others };
}

async function load() {
  plan.value = null;
  result.value = null;
  error.value = "";
  failure.value = "";
  try {
    const read = (await api<{ plan: InstallPlan }>(`/repositories/${encodeURIComponent(name.value)}/plan`)).plan;
    selection.value = { ...read.selection };
    installedHere.value = false;
    retrySource.value = null;
    bare.value = false;
    env.value = initialEnv(read.blueprint?.check.blueprint?.env ?? []);
    tokenValues.value = {};
    previewChoices.value = initialPreviews(read.previews);
    memoryMode.value = "accept";
    memorySize.value = "";
    settingsBlocked.value = false;
    // Already a Proto: the result of its installation, while it keeps one.
    if (read.status === "proto") {
      const { repositories } = await api<{ repositories: Repository[] }>("/repositories");
      result.value = repositories.find((repository) => repository.name === name.value)?.install ?? null;
    }
    plan.value = read;
    await loadRetrySource();
  } catch (caught) {
    error.value = errorMessage(caught);
  }
}

/**
 * The Blueprint and the MCP servers of the Proto an installation left incomplete, opened from the list: to ask again for
 * the values of a step that takes them, never kept.
 */
async function loadRetrySource() {
  if (installedHere.value || pendingSecret.value.length === 0 || retrySource.value || !result.value) return;
  const proto = result.value.proto;
  try {
    const [{ blueprint }, { mcp }] = await Promise.all([
      api<{ blueprint: ProtoBlueprint }>(`/protos/${encodeURIComponent(proto)}/blueprint`),
      api<{ mcp: McpConfig }>(mcpPath(proto)),
    ]);
    retrySource.value = { check: blueprint.check, path: blueprint.path, tokens: missingTokens(mcp, blueprint.check?.blueprint?.mcp_tokens ?? []) };
    env.value = initialEnv(blueprint.check?.blueprint?.env ?? [], env.value);
  } catch (caught) {
    failure.value = errorMessage(caught);
  }
}

/** The selection of the review: the values of the Blueprint unless installed bare, the tokens typed. */
function reviewedSelection(): InstallSelection {
  return {
    ...selection.value,
    blueprint: !planBare.value,
    env: planVariables.value ? selectedEnv(planVariables.value, env.value) : {},
    mcp_tokens: selectedTokens(plan.value?.mcp_tokens ?? [], tokenValues.value),
    ...settingsSelection(),
    pulsars: planPulsars.value ? selection.value.pulsars.filter((pulsar) => planPulsars.value!.some((each) => each.name === pulsar)) : [],
  };
}

/** The Previews and the ceiling of memory of the selection: those of its Blueprint as suggested when installed bare. */
function settingsSelection(): Pick<InstallSelection, "memory_max" | "previews"> {
  if (planBare.value) return { memory_max: true, previews: true };
  return { memory_max: selectedMemory(memoryMode.value, memorySize.value), previews: selectedPreviews(previewChoices.value) };
}

/** The selection to run a step again: what was reviewed here, and the values asked again for the steps that take them. */
function retrySelection(): Partial<InstallSelection> {
  const given: Partial<InstallSelection> = installedHere.value
    ? { mcp_servers: selection.value.mcp_servers, blueprint: !planBare.value, ...settingsSelection(), pulsars: reviewedSelection().pulsars }
    : {};
  if (pendingSecret.value.includes("env")) {
    given.blueprint = !retryBare.value;
    given.env = retryVariables.value ? selectedEnv(retryVariables.value, env.value) : {};
  }
  if (pendingSecret.value.includes("mcp-tokens")) given.mcp_tokens = selectedTokens(retryTokens.value ?? [], tokenValues.value);
  return given;
}

/** Installs the repository, or runs a failed step again (step); the password and the values go to the API once, never kept. */
async function install(step: InstallStepName | null = null) {
  if (busy.value || !password.value) return;
  const typed = password.value;
  password.value = "";
  busy.value = true;
  failure.value = "";
  try {
    const path = `/repositories/${encodeURIComponent(name.value)}/install${step ? "/retry" : ""}`;
    const answer = await api<{ result: InstallResult; error?: string }>(path, {
      method: "POST",
      body: { password: typed, selection: step ? retrySelection() : reviewedSelection(), ...(step ? { step } : {}) },
    });
    if (!step) installedHere.value = true;
    result.value = answer.result;
    failure.value = answer.error ?? "";
    // Once every step is done, the values typed are dropped; until then, those still needed stay in the form.
    if (answer.result.complete) {
      env.value = {};
      tokenValues.value = {};
    }
  } catch (caught) {
    failure.value = errorMessage(caught);
  }
  busy.value = false;
}

const stepIcon = (status: string) => (status === "done" ? CircleCheck : status === "failed" ? CircleX : Clock);
const stepTone = (status: string) => (status === "done" ? "text-success" : status === "failed" ? "text-destructive" : "text-muted-foreground");

watch(name, load);
onMounted(load);
</script>

<template>
  <div class="mx-auto flex w-full max-w-4xl flex-col gap-4">
    <div class="grid gap-2">
      <Button variant="ghost" size="sm" class="w-fit" as-child>
        <RouterLink :to="{ name: 'repositories' }">
          <ArrowLeft />
          {{ t("repositories.back") }}
        </RouterLink>
      </Button>
      <h1 class="text-2xl font-semibold tracking-tight break-all">{{ t("repositories.reviewTitle", { name }) }}</h1>
      <p v-if="plan?.installable" class="text-sm text-muted-foreground">
        {{ t("repositories.reviewDescription", { commit: (plan.commit ?? "").slice(0, 12) }) }}
      </p>
    </div>
    <p v-if="error" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ error }}</p>

    <Card v-if="plan === null && !error" class="gap-3 p-4 card-elevated">
      <p class="text-sm text-muted-foreground">{{ t("repositories.reading") }}</p>
      <Skeleton v-for="index in 4" :key="index" class="h-10 w-full" />
    </Card>

    <template v-else-if="plan">
      <Card v-if="!plan.installable && result === null" class="gap-2 border-destructive/40 px-5 py-4">
        <p class="flex items-center gap-2 font-medium">
          <StateBadge :state="plan.status" :label="t(`repositories.statuses.${plan.status}`)" />
          {{ t("repositories.cannotInstall") }}
        </p>
        <p class="text-sm text-muted-foreground">{{ plan.reason }}</p>
        <Button v-if="plan.status === 'proto'" variant="outline" size="sm" class="w-fit" as-child>
          <RouterLink :to="{ name: 'proto', params: { name: plan.proto } }">{{ t("repositories.openProto") }}</RouterLink>
        </Button>
      </Card>

      <template v-if="plan.installable && result === null">
        <BlueprintReviewCard v-model:bare="bare" :blueprint="planBlueprint" />
        <InstallValuesCard v-model:env="env" v-model:token-values="tokenValues" :variables="planVariables" :tokens="plan.mcp_tokens" />
        <InstallSettingsCard
          v-if="!planBare"
          :key="`review-${plan.commit}`"
          v-model:previews="previewChoices"
          v-model:memory-mode="memoryMode"
          v-model:memory-size="memorySize"
          v-model:blocked="settingsBlocked"
          :repository="plan.proto"
          :domain="plan.domain"
          :plan-previews="plan.previews"
          :suggested-memory="plan.memory_max"
          :suggested-memory-error="plan.memory_max_error"
        />
        <InstallPulsarsCard v-model:enabled="selection.pulsars" :pulsars="planPulsars" :privileged="planPrivileged" />

        <Card class="card-elevated">
          <CardHeader>
            <CardTitle>{{ t("repositories.claudeMd") }}</CardTitle>
          </CardHeader>
          <CardContent>
            <a v-if="plan.claude_md" :href="plan.claude_md.url" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1.5 text-sm text-primary underline-offset-4 hover:underline">
              <ExternalLink class="size-4" aria-hidden="true" />
              {{ t("repositories.claudeMdLink", { path: plan.claude_md.path }) }}
            </a>
            <p v-else class="text-sm text-muted-foreground">{{ t("repositories.noClaudeMd") }}</p>
          </CardContent>
        </Card>

        <Card v-if="warnings" class="border-warning/40 bg-warning/5">
          <CardHeader>
            <CardTitle class="flex items-center gap-2">
              <TriangleAlert class="size-5 shrink-0 text-warning" aria-hidden="true" />
              {{ t("repositories.warnings") }}
            </CardTitle>
            <CardDescription>{{ t("repositories.warningsDescription") }}</CardDescription>
          </CardHeader>
          <CardContent>
            <ul class="grid gap-3">
              <li v-for="(hook, index) in plan.hooks" :key="`hook-${index}`" class="grid gap-1">
                <span class="text-sm font-medium">
                  {{ hook.matcher ? t("repositories.hookMatcher", { event: hook.event, matcher: hook.matcher }) : t("repositories.hook", { event: hook.event }) }}
                  <span class="font-mono text-xs font-normal text-muted-foreground"> · {{ hook.file }}</span>
                </span>
                <pre class="overflow-x-auto rounded-md bg-muted px-3 py-2 font-mono text-xs whitespace-pre-wrap break-all">{{ hook.command }}</pre>
              </li>
              <li v-for="plugin in plan.plugins" :key="`plugin-${plugin.file}-${plugin.plugin}`" class="text-sm">
                {{ plugin.enabled ? t("repositories.plugin", { plugin: plugin.plugin }) : t("repositories.pluginDisabled", { plugin: plugin.plugin }) }}
                <span class="font-mono text-xs text-muted-foreground"> · {{ plugin.file }}</span>
              </li>
              <li v-for="marketplace in plan.marketplaces" :key="`marketplace-${marketplace.file}-${marketplace.name}`" class="text-sm">
                {{ t("repositories.marketplace", { name: marketplace.name }) }}
                <span v-if="marketplace.repository" class="font-mono text-xs text-muted-foreground break-all"> · {{ marketplace.repository }}</span>
              </li>
            </ul>
          </CardContent>
        </Card>

        <Card class="card-elevated">
          <CardHeader>
            <CardTitle class="flex items-center gap-2">
              <component :is="ICONS.mcp" class="size-5 shrink-0" aria-hidden="true" />
              {{ t("repositories.mcpServers") }}
            </CardTitle>
            <CardDescription>{{ t("repositories.mcpDescription") }}</CardDescription>
          </CardHeader>
          <CardContent>
            <p v-if="plan.mcp_servers.length === 0" class="text-sm text-muted-foreground">{{ t("repositories.noMcp") }}</p>
            <ul v-else class="grid gap-1">
              <li v-for="server in plan.mcp_servers" :key="server.name" class="flex items-start gap-3 rounded-md p-2 hover:bg-muted/50">
                <Checkbox
                  :id="`mcp-${server.name}`"
                  class="mt-0.5"
                  :disabled="server.error !== null"
                  :model-value="selection.mcp_servers.includes(server.name)"
                  @update:model-value="(on) => toggleServer(server.name, on)"
                />
                <Label :for="`mcp-${server.name}`" class="grid min-w-0 flex-1 gap-0.5 font-normal">
                  <span class="font-mono text-sm font-medium">{{ server.name }}</span>
                  <span class="font-mono text-xs text-muted-foreground break-all">{{ server.config.url ?? [server.config.command, ...(server.config.args ?? [])].join(" ") }}</span>
                  <span v-if="server.error" class="text-xs text-destructive">{{ server.error }}</span>
                </Label>
              </li>
            </ul>
          </CardContent>
        </Card>

        <Card class="card-elevated">
          <CardHeader>
            <CardTitle class="flex items-center gap-2">
              <component :is="ICONS.skill" class="size-5 shrink-0" aria-hidden="true" />
              {{ t("repositories.skills") }}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p v-if="plan.skills.length === 0" class="text-sm text-muted-foreground">{{ t("repositories.noSkills") }}</p>
            <ul v-else class="grid gap-2">
              <li v-for="skill in plan.skills" :key="skill.path" class="grid gap-0.5">
                <span class="font-mono text-sm font-medium">{{ skill.name }}</span>
                <span v-if="skill.description" class="text-xs text-muted-foreground">{{ skill.description }}</span>
                <span v-if="skill.error" class="text-xs text-destructive">{{ skill.error }}</span>
              </li>
            </ul>
          </CardContent>
        </Card>

        <Card v-if="plan.errors.length" class="border-destructive/40 px-5 py-4">
          <p class="font-medium">{{ t("repositories.unread") }}</p>
          <ul class="grid list-disc gap-1 pl-5 text-sm text-muted-foreground">
            <li v-for="(unread, index) in plan.errors" :key="index" class="break-all">{{ unread }}</li>
          </ul>
        </Card>
      </template>

      <Card v-if="result" class="card-elevated">
        <CardHeader>
          <CardTitle>{{ t("repositories.result") }}</CardTitle>
          <CardDescription>
            {{ result.complete ? t("repositories.complete", { name: result.proto }) : t("repositories.incompleteDescription") }}
          </CardDescription>
        </CardHeader>
        <CardContent class="grid gap-3">
          <ol class="grid gap-2">
            <li v-for="step in result.steps" :key="step.name" class="flex flex-wrap items-start gap-3 rounded-md border px-3 py-2">
              <component :is="stepIcon(step.status)" class="mt-0.5 size-4 shrink-0" :class="stepTone(step.status)" aria-hidden="true" />
              <div class="grid min-w-0 flex-1 gap-0.5">
                <span class="text-sm font-medium">{{ t(`repositories.stepNames.${step.name}`) }}</span>
                <span class="text-xs whitespace-pre-line text-muted-foreground break-words" :class="{ 'text-destructive': step.status === 'failed' }">
                  {{ step.message ?? step.error ?? t(`repositories.stepStatuses.${step.status}`) }}
                </span>
              </div>
              <Button v-if="step.status === 'failed'" size="sm" variant="outline" :disabled="busy || !password || retryMissing.length > 0 || (retrySettings && settingsWait)" @click="install(step.name)">
                <LoaderCircle v-if="busy" class="animate-spin" />
                <RotateCcw v-else />
                {{ t("repositories.retry") }}
              </Button>
            </li>
          </ol>
          <Button v-if="result.complete" class="w-fit" as-child>
            <RouterLink :to="{ name: 'proto', params: { name: result.proto } }">{{ t("repositories.openProto") }}</RouterLink>
          </Button>
        </CardContent>
      </Card>

      <InstallSettingsCard
        v-if="retrySettings && plan"
        :key="`retry-${plan.commit}`"
        v-model:previews="previewChoices"
        v-model:memory-mode="memoryMode"
        v-model:memory-size="memorySize"
        v-model:blocked="settingsBlocked"
        :repository="plan.proto"
        :domain="plan.domain"
        :plan-previews="plan.previews"
        :suggested-memory="plan.memory_max"
        :suggested-memory-error="plan.memory_max_error"
      />

      <template v-if="pendingSecret.length">
        <BlueprintReviewCard v-if="pendingSecret.includes('env')" v-model:bare="bare" :blueprint="retryBlueprint" />
        <InstallValuesCard v-model:env="env" v-model:token-values="tokenValues" :variables="retryVariables" :tokens="retryTokens" again />
        <p v-if="retryMissing.length" class="text-sm text-destructive" role="alert">{{ t("repositories.valuesMissing", { names: retryMissing.join(", ") }) }}</p>
      </template>

      <p v-if="failure" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ failure }}</p>

      <form
        v-if="(plan.installable && result === null) || (result && !result.complete)"
        class="grid gap-3 rounded-xl border p-4"
        @submit.prevent="result || planMissing.length || settingsWait ? undefined : install()"
      >
        <div class="grid gap-2">
          <Label for="install-password">{{ t("repositories.password") }}</Label>
          <Input id="install-password" v-model="password" type="password" autocomplete="current-password" class="sm:max-w-xs" />
          <p class="text-xs text-muted-foreground">{{ result ? t("repositories.passwordRetryHint") : t("repositories.passwordHint") }}</p>
        </div>
        <p v-if="result === null && planMissing.length" class="text-sm text-destructive" role="alert">{{ t("repositories.valuesMissing", { names: planMissing.join(", ") }) }}</p>
        <p v-if="result === null && settingsWait" class="text-sm text-muted-foreground">{{ t("repositories.settingsWait") }}</p>
        <Button v-if="result === null" type="submit" class="w-fit" :disabled="busy || !password || planMissing.length > 0 || settingsWait">
          <LoaderCircle v-if="busy" class="animate-spin" />
          <Download v-else />
          {{ busy ? t("repositories.installing") : t("repositories.install") }}
        </Button>
        <Badge v-if="busy && result === null" variant="outline" class="font-normal">{{ t("repositories.installingHint") }}</Badge>
      </form>
    </template>
  </div>
</template>
