<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle } from "@lucide/vue";
import type { PlanPreview, SelectionCheck } from "../../../shared/repositories";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { api, errorMessage } from "@/lib/api";
import { ICONS } from "@/lib/icons";
import { checkedPreviews, selectedMemory, type MemoryMode, type PreviewChoice } from "@/lib/install";

// What a Blueprint sets on the platform at the installation (spec #174): its Previews, each ticked on its suggested
// subdomain, changeable, and the ceiling of memory it suggests, to accept, change or refuse. A subdomain taken or
// reserved, or a ceiling the server cannot give, is told before the installation: the plan says it of the suggestions,
// then the CLI checks again what the owner types (nebula proto install --check), and the installation waits for it.
const props = defineProps<{
  repository: string;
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
  const memory = selectedMemory(memoryMode.value, memorySize.value);
  const selection = {
    previews: checkedPreviews(previews.value).filter((preview) => preview.subdomain),
    memory_max: typeof memory === "string" && !memory ? true : memory,
  };
  try {
    const { check: answer } = await api<{ check: SelectionCheck }>(`/repositories/${encodeURIComponent(props.repository)}/check`, {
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

function setPreview(service: string, change: Partial<PreviewChoice>) {
  previews.value = previews.value.map((choice) => (choice.service === service ? { ...choice, ...change } : choice));
  scheduleCheck();
}

function setMemoryMode(mode: MemoryMode) {
  memoryMode.value = mode;
  if (mode === "change" && !memorySize.value) memorySize.value = props.suggestedMemory ?? "";
  scheduleCheck();
}

watch(memorySize, () => memoryMode.value === "change" && scheduleCheck());
refreshBlocked();
onBeforeUnmount(() => clearTimeout(timer));
</script>

<template>
  <Card v-if="planPreviews.length" class="card-elevated">
    <CardHeader>
      <CardTitle class="flex items-center gap-2">
        <component :is="ICONS.preview" class="size-5 shrink-0" aria-hidden="true" />
        {{ t("repositories.previews") }}
      </CardTitle>
      <CardDescription>{{ t("repositories.previewsDescription") }}</CardDescription>
    </CardHeader>
    <CardContent>
      <ul class="grid gap-4">
        <li v-for="choice in previews" :key="choice.service" class="flex items-start gap-3">
          <Checkbox
            :id="`preview-${choice.service}`"
            class="mt-1"
            :model-value="choice.ticked"
            @update:model-value="(on) => setPreview(choice.service, { ticked: on === true })"
          />
          <div class="grid min-w-0 flex-1 gap-1.5">
            <Label :for="`preview-${choice.service}`" class="flex flex-wrap items-center gap-2 font-normal">
              <span class="font-mono text-sm font-medium break-all">{{ choice.service }}</span>
              <Badge variant="outline" class="font-normal">
                {{ choice.port ? t("repositories.previewPort", { port: choice.port }) : t("repositories.previewDeclaredPort") }}
              </Badge>
            </Label>
            <div class="flex flex-wrap items-center gap-1 font-mono text-sm">
              <span class="text-muted-foreground">https://</span>
              <Input
                :id="`preview-subdomain-${choice.service}`"
                :model-value="choice.subdomain"
                :disabled="!choice.ticked"
                :aria-label="t('repositories.previewSubdomain', { service: choice.service })"
                :aria-invalid="choice.ticked && !!subdomainErrors[choice.service]"
                autocomplete="off"
                spellcheck="false"
                class="h-8 w-44 font-mono"
                @update:model-value="(value) => setPreview(choice.service, { subdomain: String(value) })"
              />
              <span class="text-muted-foreground break-all">.{{ domain }}</span>
            </div>
            <p v-if="choice.ticked && subdomainErrors[choice.service]" class="text-xs break-words text-destructive" role="alert">
              {{ subdomainErrors[choice.service] }}
            </p>
          </div>
        </li>
      </ul>
      <p v-if="checking" class="mt-3 flex items-center gap-2 text-xs text-muted-foreground">
        <LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />{{ t("repositories.checking") }}
      </p>
      <p v-if="failure" class="mt-3 text-xs text-destructive" role="alert">{{ failure }}</p>
    </CardContent>
  </Card>

  <Card v-if="suggestedMemory" class="card-elevated">
    <CardHeader>
      <CardTitle class="flex items-center gap-2">
        <component :is="ICONS.memory" class="size-5 shrink-0" aria-hidden="true" />
        {{ t("repositories.memory") }}
      </CardTitle>
      <CardDescription>{{ t("repositories.memoryDescription", { size: suggestedMemory }) }}</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-3">
      <ToggleGroup
        type="single"
        variant="outline"
        size="sm"
        class="w-fit flex-wrap"
        :model-value="memoryMode"
        :aria-label="t('repositories.memory')"
        @update:model-value="(value) => value && setMemoryMode(value as MemoryMode)"
      >
        <ToggleGroupItem value="accept" class="px-3">{{ t("repositories.memoryAccept", { size: suggestedMemory }) }}</ToggleGroupItem>
        <ToggleGroupItem value="change" class="px-3">{{ t("repositories.memoryChange") }}</ToggleGroupItem>
        <ToggleGroupItem value="refuse" class="px-3">{{ t("repositories.memoryRefuse") }}</ToggleGroupItem>
      </ToggleGroup>
      <div v-if="memoryMode === 'change'" class="grid gap-1.5">
        <Label for="install-memory">{{ t("repositories.memorySize") }}</Label>
        <Input id="install-memory" v-model="memorySize" autocomplete="off" spellcheck="false" class="w-32 font-mono" />
      </div>
      <p v-if="memoryMode === 'refuse'" class="text-xs text-muted-foreground">{{ t("repositories.memoryRefused") }}</p>
      <p v-if="shownMemoryError" class="text-xs break-words text-destructive" role="alert">{{ shownMemoryError }}</p>
    </CardContent>
  </Card>
</template>
