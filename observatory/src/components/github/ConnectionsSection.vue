<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { Building2, ExternalLink, KeyRound, Plus, RefreshCw, TriangleAlert, Unplug, UserRound } from "@lucide/vue";
import { type GithubConnection, isInstalled, type LostAccount, opensEveryRepository, sortedPermissions } from "../../../shared/github";
import ConnectAccountDialog from "@/components/github/ConnectAccountDialog.vue";
import DisconnectDialog from "@/components/github/DisconnectDialog.vue";
import ReconnectDialog from "@/components/github/ReconnectDialog.vue";
import StateBadge from "@/components/StateBadge.vue";
import { ListRow, RowList, SectionHeader } from "@/components/equinox";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMoment } from "@/lib/format";
import { useGithubStore } from "@/stores/github";

// The GitHub connections, in Account (ADR 0035): the organization of the Protos, then each account the owner connected,
// with its state, the permissions it really has and the Protos that depend on it. Its repositories and its permissions
// change on GitHub alone; one whose App waits to be installed is taken up again from here. While the organization of the
// Protos is not connected, at the first launch (ADR 0038), the section says so first, and connects it by the same path,
// the password typed again; once connected, it is a single one, never disconnected.
defineProps<{ index: number }>();
const { t, te } = useI18n();
const github = useGithubStore();
const connecting = ref(false);
const connectingOrganization = ref(false);
/** Whether the connections are read and the organization of the Protos is not among them. */
const noOrganization = computed(() => github.connections !== null && !github.connections.some((each) => each.managed));
const disconnecting = ref<GithubConnection | null>(null);
const reconnecting = ref<LostAccount | null>(null);

onMounted(() => void github.open());

// The Inbox and the page of a Proto lead to one connection: shown once it is listed.
const route = useRoute();
const asked = route.hash.slice(1);
const showAsked = async () => {
  if (!asked || (github.connections === null && !github.error)) return false;
  await nextTick();
  (document.getElementById(asked) ?? document.getElementById("account-github"))?.scrollIntoView({ block: "center" });
  return true;
};
onMounted(async () => {
  if (await showAsked()) return;
  const stop = watch(
    () => [github.connections, github.error],
    async () => (await showAsked()) && stop(),
  );
});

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
      // The App of the settings, before the Forge, is never connected again from here.
      return t(connection.managed ? (connection.app.slug ? "github.hints.needsKeyOrganization" : "github.hints.needsKeyManaged") : "github.hints.needsKey");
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
    <div
      v-if="noOrganization"
      id="github-organization"
      class="flex flex-col gap-3 rounded-[14px] bg-highlight-soft px-4 py-3.5 shadow-[inset_0_0_0_1px_var(--highlight)] sm:flex-row sm:items-center sm:justify-between"
      role="status"
    >
      <div class="flex min-w-0 items-start gap-3">
        <Building2 class="mt-0.5 size-5 shrink-0 text-highlight" aria-hidden="true" />
        <div class="flex min-w-0 flex-col gap-1">
          <b>{{ t("github.organization.missing") }}</b>
          <span class="text-sm text-mute">{{ t("github.organization.missingHint") }}</span>
        </div>
      </div>
      <Button size="lg" class="shrink-0" @click="connectingOrganization = true">
        <Plus aria-hidden="true" />
        {{ t("github.organization.open") }}
      </Button>
    </div>
    <Skeleton v-if="github.connections === null && !github.error" class="h-16" :aria-label="t('github.loading')" />
    <RowList v-else-if="github.connections">
      <ListRow v-for="connection in github.connections" :id="`github-${connection.id}`" :key="connection.id">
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
        <template #actions>
          <Button v-if="connection.manage_url && isInstalled(connection)" as="a" :href="connection.manage_url" variant="outline" size="sm" class="max-md:h-11" :aria-label="t('github.manageAccount', { account: connection.account })">
            <ExternalLink aria-hidden="true" />
            {{ t("github.manage") }}
          </Button>
          <Button v-else-if="(connection.state === 'pending-install' || connection.state === 'missing') && connection.install_url" as="a" :href="connection.install_url" size="sm" class="max-md:h-11">
            <ExternalLink aria-hidden="true" />
            {{ t("github.resume") }}
          </Button>
          <Button
            v-else-if="connection.state === 'needs-key' && (!connection.managed || connection.app.slug)"
            size="sm"
            class="max-md:h-11"
            :aria-label="t('github.reconnect.account', { account: connection.account })"
            @click="reconnecting = connection"
          >
            <KeyRound aria-hidden="true" />
            {{ t("github.reconnect.open") }}
          </Button>
          <Button v-if="!connection.managed" variant="destructive" size="sm" class="max-md:h-11" :aria-label="t('github.disconnect.account', { account: connection.account })" @click="disconnecting = connection">
            <Unplug aria-hidden="true" />
            {{ t("github.disconnect.open") }}
          </Button>
        </template>
      </ListRow>
      <ListRow v-for="gone in github.disconnected" :id="`github-${gone.id}`" :key="gone.id">
        <template #icon><component :is="gone.kind === 'user' ? UserRound : Building2" /></template>
        <span class="flex flex-wrap items-center gap-2">
          <b class="break-all">{{ gone.account }}</b>
          <StateBadge state="disconnected" :label="t('github.disconnected.label')" />
        </span>
        <template #description>
          {{ t("github.disconnected.hint") }}
          <span v-if="!gone.uninstalled" class="mt-2 flex items-start gap-2 text-warn">
            <TriangleAlert class="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span>{{ t("github.disconnected.installed") }}</span>
          </span>
          <span class="mt-2 flex flex-wrap items-center gap-x-2">
            <span>{{ t("github.disconnected.protos") }}</span>
            <RouterLink
              v-for="proto in gone.protos"
              :key="proto"
              :to="{ name: 'proto', params: { name: proto } }"
              class="inline-flex min-h-11 items-center font-medium break-all md:min-h-0"
            >{{ proto }}</RouterLink>
          </span>
          <a :href="gone.delete_url" class="mt-1 inline-flex min-h-11 items-center gap-1.5 md:min-h-0">
            {{ t("github.disconnect.delete") }}
            <ExternalLink class="size-3.5 shrink-0" aria-hidden="true" />
          </a>
        </template>
        <template #actions>
          <Button size="sm" class="max-md:h-11" :aria-label="t('github.reconnect.account', { account: gone.account })" @click="reconnecting = gone">
            <KeyRound aria-hidden="true" />
            {{ t("github.reconnect.open") }}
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
    <ConnectAccountDialog v-model:open="connectingOrganization" organization />
    <DisconnectDialog v-model:connection="disconnecting" />
    <ReconnectDialog v-model:account="reconnecting" />
  </section>
</template>
