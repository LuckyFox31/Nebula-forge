<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { Building2, ExternalLink, Plus, RefreshCw, UserRound } from "@lucide/vue";
import type { GithubConnection } from "../../../shared/github";
import ConnectAccountDialog from "@/components/github/ConnectAccountDialog.vue";
import StateBadge from "@/components/StateBadge.vue";
import { ListRow, RowList, SectionHeader } from "@/components/equinox";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useGithubStore } from "@/stores/github";

// The GitHub connections, in Account (ADR 0035): the organization of the Protos, managed by Ansible, then each account
// the owner connected, with its state; one whose App waits to be installed is taken up again from here.
defineProps<{ index: number }>();
const { t } = useI18n();
const github = useGithubStore();
const connecting = ref(false);

onMounted(() => void github.load());

/** What a connection is: its kind, its level, the creation of repositories. */
function description(connection: GithubConnection): string {
  return [
    t(`github.kinds.${connection.kind}`),
    ...(connection.level ? [t(`github.levels.${connection.level}`)] : []),
    ...(connection.create_repositories ? [t("github.creates")] : []),
  ].join(" · ");
}
</script>

<template>
  <section class="flex flex-col gap-5" aria-labelledby="account-github">
    <SectionHeader id="account-github" :index="index" :title="t('github.title')" />
    <p class="-mt-2 text-sm text-mute">{{ t("github.description") }}</p>
    <p v-if="github.error" role="alert" class="m-0 text-sm break-words text-bad">{{ github.error }}</p>
    <Skeleton v-if="github.connections === null && !github.error" class="h-16" :aria-label="t('github.loading')" />
    <RowList v-else-if="github.connections">
      <ListRow v-for="connection in github.connections" :key="connection.id">
        <template #icon><component :is="connection.kind === 'user' ? UserRound : Building2" /></template>
        <span class="flex flex-wrap items-center gap-2">
          <b class="break-all">{{ connection.account }}</b>
          <Badge v-if="connection.managed" variant="outline" class="font-normal">{{ t("github.managed") }}</Badge>
          <StateBadge v-if="connection.state" :state="connection.state" :label="t(`github.states.${connection.state}`)" />
        </span>
        <template #description>
          {{ connection.managed ? t("github.managedHint") : description(connection) }}
          <span v-if="connection.state === 'pending-install'" class="mt-1 block">{{ t("github.pendingHint") }}</span>
          <span v-if="connection.error" class="mt-1 block break-words text-warn">{{ t("github.lastKnown", { error: connection.error }) }}</span>
        </template>
        <template v-if="connection.state === 'pending-install' && connection.install_url" #actions>
          <Button as="a" :href="connection.install_url" size="sm" class="max-md:h-11">
            <ExternalLink aria-hidden="true" />
            {{ t("github.resume") }}
          </Button>
        </template>
      </ListRow>
    </RowList>
    <div class="flex flex-col gap-2.5 sm:flex-row">
      <Button size="lg" @click="connecting = true">
        <Plus aria-hidden="true" />
        {{ t("github.connect.open") }}
      </Button>
      <Button variant="outline" size="lg" :disabled="github.refreshing" @click="github.refresh()">
        <RefreshCw :class="{ 'animate-spin': github.refreshing }" aria-hidden="true" />
        {{ t("github.refresh") }}
      </Button>
    </div>
    <ConnectAccountDialog v-model:open="connecting" />
  </section>
</template>
