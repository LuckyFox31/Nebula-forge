<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ArrowRight, ExternalLink, RefreshCw, Search } from "@lucide/vue";
import type { Repository, RepositoryList } from "../../shared/repositories";
import { MonoLabel, SectionHeader } from "@/components/equinox";
import ReadyCard from "@/components/repositories/ReadyCard.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { api, errorMessage } from "@/lib/api";
import {
  REPOSITORY_FILTERS,
  filterCounts,
  inFilter,
  isReady,
  matching,
  repositoryKind,
  type RepositoryFilter,
  type RepositoryKind,
} from "@/lib/repository-kinds";

// The repositories of the organization of the Protos (spec #174, spec #195): a headline of how many there are and how
// many are ready, the section "Ready to install" (those installable, and the Protos whose installation stopped at a step,
// to take it up), then every repository, filtered by status. Only what GitHub and Nebula already say of each (name,
// private or not, description, archived, an installation incomplete and its step): never what they hold, which the
// review reads, for one (ADR 0033).
const { t } = useI18n();
const list = ref<RepositoryList | null>(null);
const loading = ref(false);
const error = ref("");
const query = ref("");
const filter = ref<RepositoryFilter>("all");

const repositories = computed(() => list.value?.repositories ?? []);
const typed = computed(() => matching(repositories.value, query.value));
const ready = computed(() => typed.value.filter(isReady));
const counts = computed(() => filterCounts(repositories.value));
const rows = computed(() => typed.value.filter((repository) => inFilter(repositoryKind(repository), filter.value)));

/** The chip of each kind: its colour, and its label. */
const CHIP: Record<RepositoryKind, "outline" | "ok" | "warn" | "destructive"> = {
  installable: "ok",
  incomplete: "warn",
  proto: "outline",
  invalid: "destructive",
  archived: "outline",
};

/** What is told under a row: why it cannot be installed, that its installation stopped, its description, private. */
function note(repository: Repository): string {
  const kind = repositoryKind(repository);
  const parts = [
    kind === "incomplete" ? t("repositories.incompleteNote") : null,
    repository.description,
    (kind === "invalid" || kind === "archived") && repository.reason ? repository.reason : null,
    repository.private ? t("repositories.privateNote") : null,
  ];
  return parts.filter(Boolean).join(" · ");
}

function choose(value: unknown) {
  // A segment pressed again stays on: a filter is always chosen.
  if (typeof value === "string" && (REPOSITORY_FILTERS as readonly string[]).includes(value)) filter.value = value as RepositoryFilter;
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    list.value = await api<RepositoryList>("/repositories");
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

onMounted(load);
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1400px] flex-col gap-9">
    <header class="flex flex-wrap items-end gap-5">
      <div class="flex max-w-[760px] flex-col gap-3">
        <MonoLabel>{{ list ? t("repositories.eyebrow", { organization: list.organization }) : t("nav.repositories") }}</MonoLabel>
        <h1 class="m-0 font-display text-[38px] leading-none font-semibold tracking-[-0.035em] md:text-[56px]">
          <template v-if="list">
            {{ t("repositories.headlineCount", { n: repositories.length }, repositories.length) }},
            <span class="text-highlight">{{ t("repositories.headlineReady", { n: counts.installable }, counts.installable) }}</span>
          </template>
          <template v-else>{{ t("nav.repositories") }}</template>
        </h1>
        <p class="m-0 text-[15px] leading-normal text-mute">{{ t("repositories.description") }}</p>
      </div>
      <div class="flex w-full flex-wrap gap-2.5 sm:ml-auto sm:w-auto">
        <label class="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-lg px-3 text-mute shadow-[inset_0_0_0_1px_var(--line)] focus-within:outline-2 focus-within:outline-highlight sm:w-56 sm:flex-none">
          <Search class="size-4 shrink-0" aria-hidden="true" />
          <input
            v-model="query"
            type="search"
            :placeholder="t('repositories.filter')"
            :aria-label="t('repositories.filter')"
            class="min-w-0 flex-1 border-0 bg-transparent text-sm text-ink outline-none placeholder:text-faint"
          />
        </label>
        <Button variant="outline" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin motion-reduce:animate-none': loading }" />
          {{ t("common.refresh") }}
        </Button>
      </div>
    </header>
    <p v-if="error" class="text-sm whitespace-pre-line text-bad" role="alert">{{ error }}</p>

    <div v-if="list === null && !error" class="flex flex-col gap-3" role="status" :aria-label="t('repositories.loading')">
      <Skeleton v-for="index in 6" :key="index" class="h-14 w-full" />
    </div>
    <p v-else-if="list && repositories.length === 0" class="max-w-xl text-sm text-mute">{{ t("repositories.empty") }}</p>

    <template v-else-if="list">
      <section class="flex flex-col gap-4" aria-labelledby="repositories-ready">
        <SectionHeader id="repositories-ready" :index="1" :title="t('repositories.ready')" />
        <p v-if="ready.length === 0" class="text-sm text-mute">{{ query.trim() ? t("repositories.noMatch") : t("repositories.noneReady") }}</p>
        <div v-else class="grid gap-5 sm:grid-cols-[repeat(auto-fill,minmax(300px,1fr))]">
          <ReadyCard v-for="repository in ready" :key="repository.name" :repository="repository" />
        </div>
      </section>

      <section class="flex flex-col gap-4" aria-labelledby="repositories-every">
        <SectionHeader id="repositories-every" :index="2" :title="t('repositories.every')">
          <template #action>
            <ToggleGroup type="single" class="flex-wrap" :model-value="filter" :aria-label="t('repositories.show')" @update:model-value="choose">
              <ToggleGroupItem v-for="each in REPOSITORY_FILTERS" :key="each" :value="each">
                {{ t(`repositories.filters.${each}`) }}
                <span class="font-mono text-[11px] opacity-80">{{ counts[each] }}</span>
              </ToggleGroupItem>
            </ToggleGroup>
          </template>
        </SectionHeader>
        <p v-if="rows.length === 0" class="text-sm text-mute">{{ t("repositories.noMatch") }}</p>
        <ul v-else class="m-0 flex list-none flex-col border-b border-line p-0">
          <li v-for="repository in rows" :key="repository.name" class="flex min-h-[60px] flex-wrap items-center gap-3.5 border-t border-line py-2.5">
            <span class="flex min-w-0 flex-[1_1_260px] flex-col gap-1.5">
              <span class="flex flex-wrap items-center gap-2.5">
                <span
                  class="font-mono text-[15px] font-medium break-all"
                  :class="['invalid', 'archived'].includes(repositoryKind(repository)) ? 'text-mute' : 'text-ink'"
                  >{{ repository.name }}</span
                >
                <Badge :variant="CHIP[repositoryKind(repository)]">{{ t(`repositories.statuses.${repositoryKind(repository)}`) }}</Badge>
              </span>
              <span v-if="note(repository)" class="text-[13px] text-faint">{{ note(repository) }}</span>
            </span>
            <span class="flex gap-2">
              <Button variant="outline" size="sm" as-child>
                <a :href="repository.url" target="_blank" rel="noopener noreferrer" :aria-label="t('repositories.githubOf', { name: repository.name })">
                  {{ t("repositories.github") }}<ExternalLink />
                </a>
              </Button>
              <Button v-if="repositoryKind(repository) === 'installable'" size="sm" as-child>
                <RouterLink :to="{ name: 'repositories-review', params: { repository: repository.name } }">
                  {{ t("repositories.review") }}<ArrowRight /><span class="sr-only">: {{ repository.name }}</span>
                </RouterLink>
              </Button>
              <Button v-else-if="repositoryKind(repository) === 'incomplete'" size="sm" as-child>
                <RouterLink :to="{ name: 'repositories-review', params: { repository: repository.name } }">
                  {{ t("repositories.resumeShort") }}<span class="sr-only">: {{ repository.name }}</span>
                </RouterLink>
              </Button>
              <Button v-else-if="repositoryKind(repository) === 'proto'" variant="outline" size="sm" as-child>
                <RouterLink :to="{ name: 'proto', params: { name: repository.name } }">
                  {{ t("repositories.openProto") }}<span class="sr-only">: {{ repository.name }}</span>
                </RouterLink>
              </Button>
            </span>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>
