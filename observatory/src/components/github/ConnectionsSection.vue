<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { Building2, ExternalLink, Plus, RefreshCw, TriangleAlert, UserRound } from "@lucide/vue";
import { type GithubConnection, isInstalled, opensEveryRepository, sortedPermissions } from "../../../shared/github";
import ConnectAccountDialog from "@/components/github/ConnectAccountDialog.vue";
import StateBadge from "@/components/StateBadge.vue";
import { ListRow, RowList, SectionHeader } from "@/components/equinox";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMoment } from "@/lib/format";
import { useGithubStore } from "@/stores/github";

// The GitHub connections, in Account (ADR 0035): the organization of the Protos, managed by Ansible, then each account
// the owner connected, with its state, the permissions it really has and the Protos that depend on it. Its repositories
// and its permissions change on GitHub alone; one whose App waits to be installed is taken up again from here.
defineProps<{ index: number }>();
const { t, te } = useI18n();
const github = useGithubStore();
const connecting = ref(false);

onMounted(() => void github.open());

/** What a connection is: its kind, and until GitHub tells its permissions, what was chosen for it. */
function description(connection: GithubConnection): string {
  if (connection.managed || isInstalled(connection)) return t(`github.kinds.${connection.kind}`);
  return [
    t(`github.kinds.${connection.kind}`),
    ...(connection.level ? [t(`github.levels.${connection.level}`)] : []),
    ...(connection.create_repositories ? [t("github.creates")] : []),
  ].join(" · ");
}

/** The text of a name or a level GitHub gives: as is when Nebula does not know it. */
const named = (key: string, name: string) => (te(`github.${key}.${name}`) ? t(`github.${key}.${name}`) : name);

/** What a state asks the owner to do, or what to know of it. */
function hint(connection: GithubConnection): string | null {
  switch (connection.state) {
    case "pending-install":
      return t("github.pendingHint");
    case "suspended":
      return t("github.hints.suspended");
    case "missing":
      return t(connection.managed ? "github.hints.missingManaged" : "github.hints.missing");
    case "needs-key":
      return t(connection.managed ? "github.hints.needsKeyManaged" : "github.hints.needsKey");
    default:
      return null;
  }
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
          {{ description(connection) }}
          <span v-if="connection.managed" class="mt-1 block">{{ t("github.managedHint") }}</span>
          <span v-if="hint(connection)" class="mt-1 block">{{ hint(connection) }}</span>
          <span v-if="connection.error" class="mt-1 block break-words text-warn">
            {{ t("github.lastKnown", { error: connection.error }) }}
            <template v-if="connection.read_at">{{ t("github.readAt", { when: formatMoment(connection.read_at) }) }}</template>
          </span>
          <span v-if="opensEveryRepository(connection)" class="mt-2 flex items-start gap-2 text-warn">
            <TriangleAlert class="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span>{{ t("github.allRepositories") }}</span>
          </span>
          <span v-if="isInstalled(connection) && connection.permissions" class="mt-2 flex flex-wrap items-center gap-1.5">
            <span>{{ t("github.permissionsLabel") }}</span>
            <Badge v-for="[name, level] in sortedPermissions(connection)" :key="name" variant="outline" class="font-normal">
              {{ t("github.permission", { name: named("permissions", name), level: named("access", level) }) }}
            </Badge>
          </span>
          <span class="mt-2 flex flex-wrap items-center gap-x-2">
            <template v-if="connection.protos.length">
              <span>{{ t("github.protos") }}</span>
              <RouterLink
                v-for="proto in connection.protos"
                :key="proto"
                :to="{ name: 'proto', params: { name: proto } }"
                class="inline-flex min-h-11 items-center font-medium break-all md:min-h-0"
              >{{ proto }}</RouterLink>
            </template>
            <template v-else>{{ t("github.noProto") }}</template>
          </span>
          <span v-if="connection.permissions_url && isInstalled(connection)" class="mt-1 block">
            <a :href="connection.permissions_url" class="inline-flex min-h-11 items-center gap-1.5 md:min-h-0">
              {{ t("github.changePermissions") }}
              <ExternalLink class="size-3.5 shrink-0" aria-hidden="true" />
            </a>
            <span class="block">{{ t("github.approve") }}</span>
          </span>
        </template>
        <template v-if="connection.manage_url && isInstalled(connection)" #actions>
          <Button as="a" :href="connection.manage_url" variant="outline" size="sm" class="max-md:h-11" :aria-label="t('github.manageAccount', { account: connection.account })">
            <ExternalLink aria-hidden="true" />
            {{ t("github.manage") }}
          </Button>
        </template>
        <template v-else-if="(connection.state === 'pending-install' || connection.state === 'missing') && connection.install_url" #actions>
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
