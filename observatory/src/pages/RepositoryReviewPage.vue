<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { ArrowLeft } from "@lucide/vue";
import type { ProtoBlueprint } from "../../shared/blueprint";
import { mcpPath, type McpConfig } from "../../shared/mcp";
import {
  SECRET_STEPS,
  type InstallPlan,
  type InstallResult,
  type InstallSelection,
  type InstallStep,
  type InstallStepName,
  type PlanToken,
} from "../../shared/repositories";
import { MonoLabel } from "@/components/equinox";
import BlueprintSection from "@/components/repositories/BlueprintSection.vue";
import EnclosureCodeSection from "@/components/repositories/EnclosureCodeSection.vue";
import InstallPanel from "@/components/repositories/InstallPanel.vue";
import McpServersSection from "@/components/repositories/McpServersSection.vue";
import PreviewsMemorySection from "@/components/repositories/PreviewsMemorySection.vue";
import ProtoNameField from "@/components/repositories/ProtoNameField.vue";
import PulsarsSection from "@/components/repositories/PulsarsSection.vue";
import SkillsSection from "@/components/repositories/SkillsSection.vue";
import ValuesSection from "@/components/repositories/ValuesSection.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import {
  initialEnv,
  initialPreviews,
  missingTokens,
  missingVariables,
  renamedPreviews,
  selectedEnv,
  selectedMemory,
  selectedPreviews,
  selectedTokens,
  type MemoryMode,
  type PreviewChoice,
} from "@/lib/install";
import { panelPhase, resultSteps, reviewSteps, runningSteps, stepOrder } from "@/lib/install-panel";

// The review screen of a repository before it becomes a Proto (spec #174, spec #195), in numbered sections: 01 its
// Blueprint checked (invalid, it can only be installed bare), 02 the values it asks for (variables, MCP tokens), 03 its
// Previews and ceiling of memory, 04 its Pulsars and request for a Privileged Proto, 05 what its Claude settings run in the
// enclosure, 06 its MCP servers to tick (none by default), 07 its Skills and CLAUDE.md. Beside them, the panel of the
// installation: installed once the password is typed again, it follows each step as the CLI saves it (nebula proto
// install --progress), then shows the result, a failed step run again from there. A Proto whose installation is
// incomplete opens on its result. The values are sent once, never kept: a step that takes them, run again, asks for them
// again, from the plan read here or else from the Blueprint and the MCP servers of the Proto created. Nothing of the
// repository is read before this screen (ADR 0033).
const { t } = useI18n();
const route = useRoute();
const account = computed(() => String(route.params.account));
/** The repository, and its account. */
const repository = computed(() => String(route.params.repository));
const fullName = computed(() => `${account.value}/${repository.value}`);
/** The name of the Proto: chosen here in a connected account, that of the repository in the organization of the Protos. */
const chosenName = ref("");
const name = computed(() => result.value?.proto ?? (plan.value?.proto_choice && plan.value.installable ? chosenName.value : (plan.value?.proto ?? repository.value)));
const nameBlocked = ref(false);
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
/** While a request runs: the steps when it started, the step run again (null for a new installation), and the
 * installation as the CLI saved it last. */
const runBefore = ref<InstallStep[] | null>(null);
const runRetry = ref<InstallStepName | null>(null);
const progress = ref<InstallStep[] | null>(null);
let poll: ReturnType<typeof setInterval> | undefined;

const planBlueprint = computed(() => plan.value?.blueprint ?? null);
const planBare = computed(() => bare.value || (planBlueprint.value !== null && !planBlueprint.value.check.valid));
/** The variables the review asks for: none when installed bare or without a Blueprint. */
const planVariables = computed(() => (planBare.value ? null : (planBlueprint.value?.check.blueprint?.env ?? null)));
const planMissing = computed(() => missingVariables(planVariables.value ?? [], env.value));
/** What the Blueprint declares that acts on its own: none when installed bare. */
const planPulsars = computed(() => (planBare.value ? null : (planBlueprint.value?.check.blueprint?.pulsars ?? null)));
const planPrivileged = computed(() => (planBare.value ? null : (planBlueprint.value?.check.blueprint?.privileged ?? null)));
/** The tokens its MCP servers reference: asked even when installed bare, as they come from its .mcp.json. */
const planTokens = computed(() => plan.value?.mcp_tokens ?? []);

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
  return installedHere.value ? planTokens.value : (retrySource.value?.tokens ?? []);
});
const retryMissing = computed(() => missingVariables(retryVariables.value ?? [], env.value));
/** Whether the steps of the ceiling or of the Previews are still to run, after an installation made here: their section
 * unlocks, a subdomain changeable before they run again. */
const retrySettings = computed(
  () =>
    installedHere.value &&
    !planBare.value &&
    !!result.value &&
    !result.value.complete &&
    result.value.steps.some((step) => (step.name === "previews" || step.name === "memory-limit") && step.status !== "done"),
);
const settingsWait = computed(() => !planBare.value && settingsBlocked.value);

/** The repository is reviewed here: its plan was read, before or after its installation from this screen. */
const reviewing = computed(() => plan.value?.installable === true);
/** The sections of the review cannot change while the installation runs, or once it ran. */
const locked = computed(() => busy.value || result.value !== null);
const showPanel = computed(() => reviewing.value || result.value !== null);
const phase = computed(() => panelPhase(busy.value, result.value));
const panelSteps = computed(() => {
  const order = stepOrder(plan.value?.steps);
  if (busy.value) return runningSteps(order, runBefore.value, progress.value, runRetry.value);
  if (result.value) return resultSteps(result.value);
  return reviewSteps(order, planBare.value);
});
const blocker = computed(() =>
  nameBlocked.value
    ? t("repositories.protoNameWait")
    : planMissing.value.length ? t("repositories.valuesMissing", { names: planMissing.value.join(", ") }) : settingsWait.value ? t("repositories.settingsWait") : "",
);
const retryBlocker = computed(() =>
  retryMissing.value.length
    ? t("repositories.valuesMissing", { names: retryMissing.value.join(", ") })
    : retrySettings.value && settingsWait.value
      ? t("repositories.settingsWait")
      : "",
);
/** Whether the values were all written: nothing to ask again. */
const valuesWritten = computed(() => result.value !== null && pendingSecret.value.length === 0);

async function load() {
  plan.value = null;
  result.value = null;
  error.value = "";
  failure.value = "";
  try {
    const path = `/repositories/${encodeURIComponent(repository.value)}/plan?repository=${encodeURIComponent(fullName.value)}`;
    const read = (await api<{ plan: InstallPlan }>(path)).plan;
    chosenName.value = read.proto;
    nameBlocked.value = read.proto_error !== null;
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
      const { install: saved } = await api<{ install: InstallResult | null }>(`/repositories/${encodeURIComponent(read.proto)}/install`);
      result.value = saved;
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
    mcp_tokens: selectedTokens(planTokens.value, tokenValues.value),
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

/** Reads, every second while a request runs, the installation as the CLI saved it after its last step. */
function follow(proto: string) {
  clearInterval(poll);
  poll = setInterval(async () => {
    try {
      const { install: saved } = await api<{ install: InstallResult | null }>(`/repositories/${encodeURIComponent(proto)}/install`);
      if (busy.value) progress.value = saved?.steps ?? null;
    } catch {
      // A reading missed: the next one tells it, and the answer of the installation ends it.
    }
  }, 1000);
}

/** Installs the repository, or runs a failed step again (step); the password and the values go to the API once, never kept. */
async function install(step: InstallStepName | null = null) {
  if (busy.value || !password.value) return;
  const proto = name.value;
  const typed = password.value;
  password.value = "";
  runBefore.value = step && result.value ? structuredClone(result.value.steps) : null;
  runRetry.value = step;
  progress.value = step ? runBefore.value : null;
  busy.value = true;
  failure.value = "";
  follow(proto);
  try {
    const path = `/repositories/${encodeURIComponent(proto)}/install${step ? "/retry" : ""}`;
    const answer = await api<{ result: InstallResult; error?: string }>(path, {
      method: "POST",
      body: { password: typed, selection: step ? retrySelection() : reviewedSelection(), ...(step ? { step } : { repository: fullName.value }) },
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
  clearInterval(poll);
  busy.value = false;
}

watch(chosenName, (proto) => (previewChoices.value = renamedPreviews(previewChoices.value, proto)));
watch(fullName, load);
onMounted(load);
onBeforeUnmount(() => clearInterval(poll));
</script>

<template>
  <div class="flex w-full flex-col gap-8 md:gap-9">
    <header class="flex max-w-[860px] flex-col gap-3.5">
      <RouterLink :to="{ name: 'repositories' }" class="inline-flex min-h-9 items-center gap-2 self-start text-sm text-link no-underline hover:underline">
        <ArrowLeft class="size-4" aria-hidden="true" />{{ t("repositories.back") }}
      </RouterLink>
      <MonoLabel>{{ t("repositories.reviewEyebrow", { repository: plan?.repository ?? fullName }) }}</MonoLabel>
      <h1 class="m-0 font-display text-[38px] leading-none font-semibold tracking-[-0.035em] break-all md:text-[56px]">{{ t("repositories.reviewTitle", { name: repository }) }}</h1>
      <p v-if="reviewing" class="m-0 text-[15px] leading-relaxed text-mute">
        {{ t("repositories.reviewRead") }} <span class="eq-mono text-ink">{{ (plan?.commit ?? "").slice(0, 12) }}</span> {{ t("repositories.reviewDescription") }}
      </p>
      <p v-else-if="result" class="m-0 text-[15px] leading-relaxed text-mute">{{ t("repositories.resumeDescription", { name }) }}</p>
    </header>
    <p v-if="error" class="text-sm whitespace-pre-line text-bad" role="alert">{{ error }}</p>

    <div v-if="plan === null && !error" class="flex flex-col gap-3" role="status">
      <p class="text-sm text-mute">{{ t("repositories.reading") }}</p>
      <Skeleton v-for="index in 4" :key="index" class="h-12 w-full" />
    </div>

    <div v-else-if="plan" class="grid items-start gap-10" :class="{ 'xl:grid-cols-[minmax(0,1fr)_380px]': showPanel }">
      <div class="flex min-w-0 flex-col gap-9">
        <div v-if="!reviewing && result === null" class="flex flex-col gap-3 rounded-card bg-raise p-5 shadow-[inset_0_0_0_1px_var(--line)]">
          <p class="flex flex-wrap items-center gap-2 font-medium">
            <Badge :variant="plan.status === 'proto' ? 'outline' : 'destructive'">{{ t(`repositories.statuses.${plan.status}`) }}</Badge>
            {{ t("repositories.cannotInstall") }}
          </p>
          <p class="text-sm text-mute">{{ plan.reason }}</p>
          <Button v-if="plan.status === 'proto'" variant="outline" class="w-fit" as-child>
            <RouterLink :to="{ name: 'proto', params: { name: plan.proto } }">{{ t("repositories.openProto") }}</RouterLink>
          </Button>
        </div>

        <template v-if="reviewing">
          <ProtoNameField
            v-if="plan.proto_choice"
            :key="plan.repository"
            v-model="chosenName"
            v-model:blocked="nameBlocked"
            :plan-error="plan.proto_error"
            :locked="locked"
          />
          <BlueprintSection v-model:bare="bare" :name="name" :blueprint="planBlueprint" :locked="busy || (locked && !pendingSecret.includes('env'))" />
          <ValuesSection
            v-if="!planBare || planTokens.length"
            v-model:env="env"
            v-model:token-values="tokenValues"
            :name="name"
            :variables="result ? retryVariables : planVariables"
            :tokens="result ? retryTokens : planTokens"
            :again="result !== null && !valuesWritten"
            :written="valuesWritten"
            :locked="busy || valuesWritten"
          />
          <PreviewsMemorySection
            v-if="!planBare"
            :key="`review-${plan.commit}`"
            v-model:previews="previewChoices"
            v-model:memory-mode="memoryMode"
            v-model:memory-size="memorySize"
            v-model:blocked="settingsBlocked"
            :proto="name"
            :domain="plan.domain"
            :plan-previews="plan.previews"
            :suggested-memory="plan.memory_max"
            :suggested-memory-error="plan.memory_max_error"
            :locked="busy || (locked && !retrySettings)"
          />
          <PulsarsSection v-if="!planBare" v-model:enabled="selection.pulsars" :name="name" :pulsars="planPulsars ?? []" :privileged="planPrivileged" :locked="locked" />
          <EnclosureCodeSection :name="name" :hooks="plan.hooks" :plugins="plan.plugins" :marketplaces="plan.marketplaces" :errors="plan.errors" :locked="locked" />
          <McpServersSection v-model:approved="selection.mcp_servers" :servers="plan.mcp_servers" :locked="locked" />
          <SkillsSection :skills="plan.skills" :claude-md="plan.claude_md" :locked="locked" />
        </template>

        <template v-else-if="result && pendingSecret.length">
          <BlueprintSection v-if="pendingSecret.includes('env')" v-model:bare="bare" :name="name" :blueprint="retryBlueprint" :locked="busy" />
          <ValuesSection v-model:env="env" v-model:token-values="tokenValues" :name="name" :variables="retryVariables" :tokens="retryTokens" again :locked="busy" />
        </template>
      </div>

      <InstallPanel
        v-if="showPanel"
        v-model:password="password"
        :name="name"
        :phase="phase"
        :steps="panelSteps"
        :blocker="blocker"
        :retry-blocker="retryBlocker"
        :failure="failure"
        @install="install()"
        @retry="(step) => install(step)"
      />
    </div>
  </div>
</template>
