<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle } from "@lucide/vue";
import type { PlanPreview, SelectionCheck } from "../../../shared/repositories";
import ReviewSection from "@/components/repositories/ReviewSection.vue";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { api, errorMessage } from "@/lib/api";
import { checkedPreviews, selectedMemory, type MemoryMode, type PreviewChoice } from "@/lib/install";

// Section 03 of the review screen (spec #174, spec #195): what a Blueprint sets on the platform at the installation, its
// Previews, each ticked on its suggested subdomain, changeable, and the ceiling of memory it suggests, to accept, change
// or refuse. A subdomain taken or
// reserved, or a ceiling the server cannot give, is told before the installation: the plan says it of the suggestions,
// then the CLI checks again what the owner types (nebula proto install --check), and the installation waits for it.
const props = defineProps<{
  /** The name of the Proto it would be, checked with them. */
  proto: string;
  /** Unchangeable: the installation runs, or ran with these. */
  locked?: boolean;
  domain: string;
  /** The Previews of the plan, each with why its suggested subdomain would be refused. */
  planPreviews: PlanPreview[];
  /** The ceiling of memory the Blueprint suggests; null without one. */
  suggestedMemory: string | null;
  /** Why the server would refuse it; null otherwise. */
  suggestedMemoryError: string | null;
}>();
const previews = defineModel<PreviewChoice[]>("previews", { required: true });
const memoryMode = defineModel<MemoryMode>("memoryMode", { required: true });
const memorySize = defineModel<string>("memorySize", { required: true });
/** Whether the installation must wait: a subdomain or a ceiling refused, or still being checked. */
const blocked = defineModel<boolean>("blocked", { required: true });

const { t } = useI18n();
/** Why each Preview would be refused, by service; the plan's at first. */
const subdomainErrors = ref<Record<string, string | null>>(
  Object.fromEntries(props.planPreviews.map((preview) => [preview.service, preview.subdomain_error])),
);
const memoryError = ref<string | null>(null);
const checking = ref(false);
const failure = ref("");
let timer: ReturnType<typeof setTimeout> | undefined;
let generation = 0;

const shownMemoryError = computed(() =>
  memoryMode.value === "accept" ? props.suggestedMemoryError : memoryMode.value === "change" ? memoryError.value : null,
);
const emptySubdomain = computed(() => previews.value.some((choice) => choice.ticked && !choice.subdomain.trim()));
const emptySize = computed(() => memoryMode.value === "change" && !memorySize.value.trim());

function refreshBlocked() {
  const refused = previews.value.some((choice) => choice.ticked && subdomainErrors.value[choice.service]);
  blocked.value = checking.value || refused || emptySubdomain.value || emptySize.value || shownMemoryError.value !== null;
}

/** Asks the CLI again, a moment after the last change: what it answers last is what is shown. */
function scheduleCheck() {
  clearTimeout(timer);
  checking.value = true;
  refreshBlocked();
  timer = setTimeout(check, 350);
}

async function check() {
  const current = ++generation;
  // Its name is told missing above.
  if (!props.proto) {
    checking.value = false;
    refreshBlocked();
    return;
  }
  const memory = selectedMemory(memoryMode.value, memorySize.value);
  const selection = {
    previews: checkedPreviews(previews.value).filter((preview) => preview.subdomain),
    memory_max: typeof memory === "string" && !memory ? true : memory,
  };
  try {
    const { check: answer } = await api<{ check: SelectionCheck }>(`/repositories/${encodeURIComponent(props.proto)}/check`, {
      method: "POST",
      body: { selection },
    });
    if (current !== generation) return;
    subdomainErrors.value = Object.fromEntries(answer.previews.map((preview) => [preview.service, preview.subdomain_error]));
    memoryError.value = answer.memory_max_error;
    failure.value = "";
  } catch (caught) {
    if (current !== generation) return;
    failure.value = errorMessage(caught);
  }
  checking.value = false;
  refreshBlocked();
}

/** What is told under a Preview: why its subdomain would be refused, that it is free, or that it is left unexposed. */
function previewNote(choice: PreviewChoice): { text: string; tone: "ok" | "bad" | "faint" } | null {
  if (!choice.ticked) return { text: t("repositories.previewUnexposed"), tone: "faint" };
  if (!choice.subdomain.trim()) return { text: t("repositories.previewEmpty"), tone: "bad" };
  const error = subdomainErrors.value[choice.service];
  if (error) return { text: error, tone: "bad" };
  if (checking.value) return null;
  return { text: t("repositories.previewAvailable", { host: `${choice.subdomain.trim()}.${props.domain}` }), tone: "ok" };
}

/** The colour of a note, by tone. */
const TONE = { ok: "text-ok", bad: "text-bad", faint: "text-faint" } as const;

function setPreview(service: string, change: Partial<PreviewChoice>) {
  previews.value = previews.value.map((choice) => (choice.service === service ? { ...choice, ...change } : choice));
  scheduleCheck();
}

function setMemoryMode(mode: MemoryMode) {
  memoryMode.value = mode;
  if (mode === "change" && !memorySize.value) memorySize.value = props.suggestedMemory ?? "";
  scheduleCheck();
}

watch(() => props.proto, scheduleCheck);
watch(memorySize, () => memoryMode.value === "change" && scheduleCheck());
refreshBlocked();
onBeforeUnmount(() => clearTimeout(timer));
</script>

<template>
  <ReviewSection :index="3" :title="t('repositories.sections.previewsMemory')" id="review-previews" :locked="locked">
    <p v-if="!planPreviews.length && !suggestedMemory" class="text-sm text-mute">{{ t("repositories.noSettings") }}</p>
    <ul v-if="planPreviews.length" class="flex flex-col">
      <li v-for="choice in previews" :key="choice.service" class="flex items-start gap-3 border-t border-line py-3 first:border-t-0">
        <Checkbox
          :id="`preview-${choice.service}`"
          class="mt-0.5"
          :model-value="choice.ticked"
          @update:model-value="(on) => setPreview(choice.service, { ticked: on === true })"
        />
        <div class="flex min-w-0 flex-1 flex-col gap-2">
          <Label :for="`preview-${choice.service}`" class="text-sm font-normal">
            <span><b class="font-semibold break-all">{{ choice.service }}</b> · {{ choice.port ? t("repositories.previewPort", { port: choice.port }) : t("repositories.previewDeclaredPort") }}</span>
          </Label>
          <div class="flex max-w-md items-center gap-2">
            <Input
              :id="`preview-subdomain-${choice.service}`"
              :model-value="choice.subdomain"
              :disabled="!choice.ticked"
              :aria-label="t('repositories.previewSubdomain', { service: choice.service })"
              :aria-invalid="choice.ticked && (!choice.subdomain.trim() || !!subdomainErrors[choice.service])"
              :aria-describedby="`preview-note-${choice.service}`"
              autocomplete="off"
              spellcheck="false"
              class="font-mono"
              @update:model-value="(value) => setPreview(choice.service, { subdomain: String(value) })"
            />
            <span class="eq-mono shrink-0 text-faint">.{{ domain }}</span>
          </div>
          <span :id="`preview-note-${choice.service}`" class="text-[13px] break-words" :class="previewNote(choice) ? TONE[previewNote(choice)!.tone] : ''" aria-live="polite">
            {{ previewNote(choice)?.text ?? "" }}
          </span>
        </div>
      </li>
    </ul>
    <p v-if="checking" class="flex items-center gap-2 text-xs text-mute">
      <LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />{{ t("repositories.checking") }}
    </p>
    <p v-if="failure" class="text-xs text-bad" role="alert">{{ failure }}</p>

    <div v-if="suggestedMemory" class="flex flex-wrap items-center gap-3.5 rounded-[14px] bg-raise-2 p-4">
      <span class="flex min-w-0 flex-[1_1_260px] flex-col gap-1">
        <span id="review-memory" class="text-sm font-medium">{{ t("repositories.memory") }}</span>
        <span class="text-[13px] text-mute">
          {{ memoryMode === "refuse" ? t("repositories.memoryRefused") : memoryMode === "change" ? t("repositories.memorySize") : t("repositories.memoryDescription", { size: suggestedMemory }) }}
        </span>
      </span>
      <ToggleGroup
        type="single"
        class="flex-wrap"
        :model-value="memoryMode"
        aria-labelledby="review-memory"
        @update:model-value="(value) => value && setMemoryMode(value as MemoryMode)"
      >
        <ToggleGroupItem value="accept">{{ t("repositories.memoryAccept", { size: suggestedMemory }) }}</ToggleGroupItem>
        <ToggleGroupItem value="change">{{ t("repositories.memoryChange") }}</ToggleGroupItem>
        <ToggleGroupItem value="refuse">{{ t("repositories.memoryRefuse") }}</ToggleGroupItem>
      </ToggleGroup>
      <div v-if="memoryMode === 'change'" class="flex w-full flex-col gap-1.5">
        <Label for="install-memory" class="sr-only">{{ t("repositories.memorySize") }}</Label>
        <Input id="install-memory" v-model="memorySize" autocomplete="off" spellcheck="false" class="w-32 font-mono" :aria-invalid="!!shownMemoryError || emptySize" />
      </div>
      <p v-if="shownMemoryError" class="w-full text-[13px] break-words text-bad" role="alert">{{ shownMemoryError }}</p>
    </div>
  </ReviewSection>
</template>
