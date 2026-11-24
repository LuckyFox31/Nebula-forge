<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import type { Proto } from "../../../shared/protos";
import SideCard from "@/components/proto-page/SideCard.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

// The access of a Proto to its repository on GitHub (ADR 0035), only when something is to do: it is lost, and why, what
// keeps running meanwhile, and where to restore it; or its repository was renamed, and how to correct its origin.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();

const access = computed(() => props.proto.github_access ?? null);
const lost = computed(() => access.value?.state === "lost");
const shown = computed(() => lost.value || access.value?.origin_outdated === true);
const account = computed(() => access.value?.account ?? access.value?.connection ?? "");
const command = computed(() => `git remote set-url origin https://github.com/${access.value?.repository}`);
</script>

<template>
  <SideCard v-if="access && shown" id="proto-github-access" :title="t('proto.githubAccess.title')">
    <template #aside>
      <Badge :variant="lost ? 'destructive' : 'outline'">{{ t(lost ? "proto.githubAccess.lost" : "proto.githubAccess.renamed") }}</Badge>
    </template>
    <template v-if="lost">
      <p class="m-0 text-[13px] leading-normal wrap-anywhere">{{ t(`proto.githubAccess.causes.${access.cause}`, { account }) }}</p>
      <p class="m-0 text-[13px] leading-normal text-mute">{{ t("proto.githubAccess.keeps") }}</p>
      <p v-if="access.error" class="m-0 text-xs text-mute wrap-anywhere">{{ t("github.lastKnown", { error: access.error }) }}</p>
      <Button as-child variant="outline" class="w-full max-md:h-11">
        <RouterLink :to="{ name: 'account', hash: `#github-${access.connection}` }">{{ t("proto.githubAccess.restore") }}</RouterLink>
      </Button>
    </template>
    <template v-else>
      <p class="m-0 text-[13px] leading-normal wrap-anywhere">{{ t("proto.githubAccess.renamedHint", { repository: access.repository }) }}</p>
      <code class="block rounded-lg bg-raise-2 px-3 py-2 font-mono text-xs wrap-anywhere select-all">{{ command }}</code>
    </template>
  </SideCard>
</template>
