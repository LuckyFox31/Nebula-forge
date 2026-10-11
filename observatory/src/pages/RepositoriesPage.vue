<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ExternalLink, RefreshCw, Search, TriangleAlert } from "@lucide/vue";
import type { Repository } from "../../shared/repositories";
import StateBadge from "@/components/StateBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { ICONS } from "@/lib/icons";

// The repositories of the organization of the Protos (spec #174), with their status: those that can be installed open
// their review screen; a Proto whose installation is incomplete opens it on its result. Never what they hold: the
// review reads that, for one.
const { t } = useI18n();
const repositories = ref<Repository[] | null>(null);
const loading = ref(false);
const error = ref("");
const filter = ref("");
const shown = computed(() => {
  const needle = filter.value.trim().toLowerCase();
  return (repositories.value ?? []).filter(
    (repository) => !needle || `${repository.name} ${repository.description ?? ""}`.toLowerCase().includes(needle),
  );
});
const incomplete = (repository: Repository) => repository.install !== null && !repository.install.complete;

async function load() {
  loading.value = true;
  error.value = "";
  try {
    repositories.value = (await api<{ repositories: Repository[] }>("/repositories")).repositories;
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

onMounted(load);
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div class="grid gap-0.5">
        <h1 class="text-2xl font-semibold tracking-tight">{{ t("repositories.title") }}</h1>
        <p class="text-sm text-muted-foreground">{{ t("repositories.description") }}</p>
      </div>
      <div class="flex w-full items-center gap-2 sm:w-auto">
        <div class="relative min-w-0 flex-1 sm:flex-none">
          <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input v-model="filter" type="search" :aria-label="t('repositories.filter')" :placeholder="t('repositories.filter')" class="w-full pl-8 sm:w-56" />
        </div>
        <Button variant="outline" :disabled="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" />
          {{ t("common.refresh") }}
        </Button>
      </div>
    </div>
    <p v-if="error" class="text-sm whitespace-pre-line text-destructive" role="alert">{{ error }}</p>

    <Card v-if="repositories === null && !error" class="gap-3 p-4 card-elevated">
      <Skeleton v-for="index in 6" :key="index" class="h-12 w-full" />
    </Card>
    <Card v-else-if="repositories?.length === 0" class="items-center gap-3 py-12 text-center card-elevated">
      <component :is="ICONS.repository" class="size-10 text-muted-foreground" aria-hidden="true" />
      <p class="max-w-md text-sm text-muted-foreground">{{ t("repositories.empty") }}</p>
    </Card>
    <template v-else-if="repositories">
      <Card class="py-2 card-elevated">
        <CardContent class="px-2">
          <p v-if="shown.length === 0" class="px-3 py-6 text-center text-sm text-muted-foreground">{{ t("repositories.noMatch") }}</p>
          <ul class="divide-y">
            <li v-for="repository in shown" :key="repository.name" class="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 py-3">
              <div class="grid min-w-0 flex-1 gap-1">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="font-mono text-sm font-medium break-all">{{ repository.name }}</span>
                  <StateBadge :state="repository.status" :label="t(`repositories.statuses.${repository.status}`)" />
                  <Badge v-if="incomplete(repository)" variant="outline" class="gap-1 border-warning/50 font-normal text-warning">
                    <TriangleAlert aria-hidden="true" />
                    {{ t("repositories.incomplete") }}
                  </Badge>
                  <Badge v-if="repository.private" variant="secondary" class="font-normal">{{ t("repositories.private") }}</Badge>
                </div>
                <p v-if="repository.description" class="text-xs text-muted-foreground">{{ repository.description }}</p>
                <p v-if="repository.reason && repository.status !== 'proto'" class="text-xs text-muted-foreground">{{ repository.reason }}</p>
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <Button variant="ghost" size="sm" as-child>
                  <a :href="repository.url" target="_blank" rel="noopener noreferrer">
                    <ExternalLink />
                    {{ t("repositories.github") }}
                  </a>
                </Button>
                <Button v-if="repository.status === 'installable' || incomplete(repository)" size="sm" as-child>
                  <RouterLink :to="{ name: 'repositories-review', params: { repository: repository.name } }">
                    {{ incomplete(repository) ? t("repositories.resume") : t("repositories.review") }}
                  </RouterLink>
                </Button>
                <Button v-else-if="repository.status === 'proto'" variant="outline" size="sm" as-child>
                  <RouterLink :to="{ name: 'proto', params: { name: repository.name } }">{{ t("repositories.openProto") }}</RouterLink>
                </Button>
              </div>
            </li>
          </ul>
        </CardContent>
      </Card>
      <p class="text-right text-xs text-muted-foreground tabular-nums">{{ t("repositories.count", { n: repositories.length }, repositories.length) }}</p>
    </template>
  </div>
</template>
