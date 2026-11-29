<script setup lang="ts">
import { computed } from "vue";
import { I18nT, useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ArrowRight, ArrowUpCircle, BellOff, Building2, DatabaseBackup, ExternalLink, FolderGit2, KeyRound, MemoryStick, ShieldQuestion, TriangleAlert, Unplug, UserX } from "@lucide/vue";
import type { PulseSummary } from "../../../shared/pulsars";
import type { Guest } from "../../../shared/guests";
import { CellGauge, ListRow } from "@/components/equinox";
import { Button } from "@/components/ui/button";
import { formatBytes, formatClock, formatList, formatMoment, formatRelative } from "@/lib/format";
import type { InboxItem } from "@/lib/sky";

// One item of the Inbox as a row of Equinox: its icon in the tone of its kind, what waits in one line
// with its subject in bold, the facts under it, its age, and the one action that answers it. Review
// and Raise ceiling lead to the page of the Proto, where the request is decided and the ceiling set;
// Reconnect and See the connection lead to the connection in Account; a repository to grant again opens
// GitHub, where that is done. See report and Extend open their panel in place (InboxList holds them). A new
// version of Nebula links to its notes: it is installed over SSH alone, never from here (ADR 0040). The
// organization of the Protos not connected yet leads to Account, where it is connected; backups and alerts
// not set up say the command that sets them up over SSH: the Observatory runs nothing on the base (ADR 0038).
// A Recovery Kit to make again names its command, sudo nebula export, run over SSH alone (#253).
const props = defineProps<{ item: InboxItem; now: number }>();
const emit = defineEmits<{ report: [pulse: PulseSummary]; extend: [guest: Guest] }>();
const { t } = useI18n();

/** The icon and its tone, by kind: bad for what broke, warn for what is about to, the accent for a request. */
const LOOK = {
  "memory-killed": { icon: MemoryStick, tone: "bad" },
  "privilege-request": { icon: ShieldQuestion, tone: "highlight" },
  "memory-near": { icon: MemoryStick, tone: "warn" },
  "github-organization": { icon: Building2, tone: "highlight" },
  "github-connection": { icon: Unplug, tone: "bad" },
  "github-repository": { icon: FolderGit2, tone: "bad" },
  "pulsar-failing": { icon: TriangleAlert, tone: "bad" },
  "guest-lost": { icon: UserX, tone: "mute" },
  "backups-missing": { icon: DatabaseBackup, tone: "warn" },
  "alerts-missing": { icon: BellOff, tone: "warn" },
  "recovery-kit": { icon: KeyRound, tone: "warn" },
  "version-available": { icon: ArrowUpCircle, tone: "highlight" },
} as const;
/** Whether the action on a connection is to connect its account again. */
const reconnects = computed(() => props.item.kind === "github-connection" && !props.item.managed && ["needs-key", "disconnected"].includes(props.item.cause));
const look = computed(() => LOOK[props.item.kind]);

/** Why the last Pulse of a failing Pulsar failed, in a few words. */
const why = computed(() => {
  if (props.item.kind !== "pulsar-failing") return "";
  const { last, proto } = props.item;
  if (last.status === "timeout") return t("inbox.pulsarFailing.timeout", { proto });
  if (last.exit_code !== null) return t("inbox.pulsarFailing.exit", { proto, code: last.exit_code });
  return t("inbox.pulsarFailing.failed", { proto });
});

/** Its age: how long it waits; the hour of the last failure of a Pulsar; now, or the last 24 hours, without a start. */
const age = computed(() => {
  const item = props.item;
  if (item.kind === "memory-killed") return t("inbox.last24h");
  if (item.since === null) return t("inbox.now");
  if (item.kind === "pulsar-failing") return formatClock(item.since);
  return formatRelative(item.since, props.now);
});
</script>

<template>
  <ListRow :tone="look.tone">
    <template #icon><component :is="look.icon" stroke-width="1.75" /></template>

    <template v-if="item.kind === 'privilege-request'">
      <I18nT keypath="inbox.privilege.title" scope="global">
        <template #proto><b>{{ item.proto }}</b></template>
      </I18nT>
    </template>
    <template v-else-if="item.kind === 'memory-near'">
      <I18nT keypath="inbox.memoryNear.title" scope="global">
        <template #proto><b>{{ item.proto }}</b></template>
        <template #used>{{ formatBytes(item.used) }}</template>
        <template #limit>{{ formatBytes(item.limit) }}</template>
      </I18nT>
    </template>
    <template v-else-if="item.kind === 'memory-killed'">
      <I18nT keypath="inbox.memoryKilled.title" scope="global" :plural="item.kills">
        <template #proto><b>{{ item.proto }}</b></template>
        <template #count>{{ item.kills }}</template>
      </I18nT>
    </template>
    <template v-else-if="item.kind === 'pulsar-failing'">
      <I18nT keypath="inbox.pulsarFailing.title" scope="global" :plural="item.failures">
        <template #pulsar><b>{{ item.pulsar }}</b></template>
        <template #count>{{ item.failures }}</template>
      </I18nT>
    </template>
    <template v-else-if="item.kind === 'github-connection'">
      <I18nT :keypath="`inbox.githubConnection.titles.${item.cause}`" scope="global">
        <template #account><b class="wrap-anywhere">{{ item.account }}</b></template>
      </I18nT>
    </template>
    <template v-else-if="item.kind === 'github-repository'">
      <I18nT keypath="inbox.githubRepository.title" scope="global">
        <template #proto><b class="wrap-anywhere">{{ item.proto }}</b></template>
      </I18nT>
    </template>
    <template v-else-if="item.kind === 'guest-lost'">
      <I18nT keypath="inbox.guestLost.title" scope="global">
        <template #email><b class="wrap-anywhere">{{ item.guest.email }}</b></template>
      </I18nT>
    </template>
    <template v-else-if="item.kind === 'github-organization'">{{ t("inbox.githubOrganization.title") }}</template>
    <template v-else-if="item.kind === 'backups-missing'">{{ t("inbox.backupsMissing.title") }}</template>
    <template v-else-if="item.kind === 'alerts-missing'">{{ t("inbox.alertsMissing.title") }}</template>
    <template v-else-if="item.kind === 'recovery-kit'">{{ item.exportedAt ? t("inbox.recoveryKit.title") : t("inbox.recoveryKit.titleNever") }}</template>
    <template v-else>
      <I18nT :keypath="item.available.major ? 'inbox.versionAvailable.titleMajor' : 'inbox.versionAvailable.title'" scope="global">
        <template #version><b>{{ item.available.version }}</b></template>
      </I18nT>
    </template>

    <template #description>
      <template v-if="item.kind === 'privilege-request'">
        <span class="wrap-anywhere">{{ t("inbox.privilege.reason", { reason: item.request.reason }) }}</span>
        · {{ t(`activity.origins.${item.request.origin}`) }}
      </template>
      <span v-else-if="item.kind === 'memory-near'" class="mt-1 flex">
        <CellGauge :value="item.used" :max="item.limit" :label="t('inbox.memoryNear.gauge', { used: formatBytes(item.used), limit: formatBytes(item.limit) })" />
      </span>
      <template v-else-if="item.kind === 'memory-killed'">
        {{
          item.used !== null && item.limit !== null
            ? t("inbox.memoryKilled.using", { used: formatBytes(item.used), limit: formatBytes(item.limit) })
            : t("inbox.memoryKilled.description")
        }}
      </template>
      <template v-else-if="item.kind === 'pulsar-failing'">{{ why }}</template>
      <template v-else-if="item.kind === 'github-connection'">
        {{ item.protos.length ? t("inbox.githubConnection.protos", { protos: formatList(item.protos) }, item.protos.length) : t("github.noProto") }}
        <span v-if="item.error" class="mt-1 block wrap-anywhere">{{ t("github.lastKnown", { error: item.error }) }}</span>
      </template>
      <span v-else-if="item.kind === 'github-repository'" class="wrap-anywhere">{{ t(`proto.githubAccess.causes.${item.cause}`, { account: item.account }) }}</span>
      <template v-else-if="item.kind === 'guest-lost'">{{ t("inbox.guestLost.description", { protos: formatList(item.guest.protos) }) }}</template>
      <template v-else-if="item.kind === 'github-organization'">{{ t("inbox.githubOrganization.description") }}</template>
      <template v-else-if="item.kind === 'backups-missing'">
        {{ t("inbox.backupsMissing.description") }}
        <code class="font-mono">sudo nebula configure backups</code>
      </template>
      <template v-else-if="item.kind === 'alerts-missing'">
        {{ t("inbox.alertsMissing.description") }}
        <code class="font-mono">sudo nebula configure alerts</code>
      </template>
      <template v-else-if="item.kind === 'recovery-kit'">
        {{ item.exportedAt ? t("inbox.recoveryKit.description", { date: formatMoment(item.exportedAt) }) : t("inbox.recoveryKit.descriptionNever") }}
        <code class="font-mono">sudo nebula export</code>
      </template>
      <template v-else>
        {{ item.available.major ? t("inbox.versionAvailable.descriptionMajor") : t("inbox.versionAvailable.description") }}
        <code class="font-mono">sudo nebula update</code>
      </template>
    </template>

    <template #meta>
      <time v-if="item.since !== null" :datetime="new Date(item.since).toISOString()" :title="formatMoment(item.since)">{{ age }}</time>
      <span v-else>{{ age }}</span>
    </template>

    <template #actions>
      <Button v-if="item.kind === 'privilege-request'" as-child size="sm" class="max-md:h-11">
        <RouterLink :to="{ name: 'proto', params: { name: item.proto } }" :aria-label="t('inbox.privilege.reviewOne', { proto: item.proto })">
          {{ t("inbox.privilege.review") }}
          <ArrowRight aria-hidden="true" />
        </RouterLink>
      </Button>
      <Button v-else-if="item.kind === 'memory-near' || item.kind === 'memory-killed'" as-child variant="outline" size="sm" class="max-md:h-11">
        <RouterLink :to="{ name: 'proto', params: { name: item.proto } }" :aria-label="t('inbox.raiseOne', { proto: item.proto })">
          {{ t("inbox.raise") }}
        </RouterLink>
      </Button>
      <Button
        v-else-if="item.kind === 'pulsar-failing'"
        variant="outline"
        size="sm"
        class="max-md:h-11"
        :aria-label="t('inbox.pulsarFailing.reportOne', { pulsar: item.pulsar, proto: item.proto })"
        @click="emit('report', item.last)"
      >
        {{ t("inbox.pulsarFailing.report") }}
      </Button>
      <Button v-else-if="item.kind === 'github-connection'" as-child variant="outline" size="sm" class="max-md:h-11">
        <RouterLink
          :to="{ name: 'account', hash: `#github-${item.connection}` }"
          :aria-label="reconnects ? t('github.reconnect.account', { account: item.account }) : t('inbox.githubConnection.openOne', { account: item.account })"
        >
          {{ reconnects ? t("github.reconnect.open") : t("inbox.githubConnection.open") }}
        </RouterLink>
      </Button>
      <Button v-else-if="item.kind === 'github-repository' && item.manageUrl" as="a" :href="item.manageUrl" variant="outline" size="sm" class="max-md:h-11" :aria-label="t('github.manageAccount', { account: item.account })">
        <ExternalLink aria-hidden="true" />
        {{ t("github.manage") }}
      </Button>
      <Button v-else-if="item.kind === 'github-repository'" as-child variant="outline" size="sm" class="max-md:h-11">
        <RouterLink :to="{ name: 'proto', params: { name: item.proto } }" :aria-label="t('inbox.githubRepository.reviewOne', { proto: item.proto })">
          {{ t("inbox.privilege.review") }}
        </RouterLink>
      </Button>
      <Button
        v-else-if="item.kind === 'guest-lost'"
        variant="outline"
        size="sm"
        class="max-md:h-11"
        :aria-label="t('inbox.guestLost.extendOne', { email: item.guest.email })"
        @click="emit('extend', item.guest)"
      >
        {{ t("inbox.guestLost.extend") }}
      </Button>
      <Button v-else-if="item.kind === 'github-organization'" as-child size="sm" class="max-md:h-11">
        <RouterLink :to="{ name: 'account', hash: '#github-organization' }">
          {{ t("inbox.githubOrganization.connect") }}
          <ArrowRight aria-hidden="true" />
        </RouterLink>
      </Button>
      <template v-else-if="item.kind === 'backups-missing' || item.kind === 'alerts-missing'" />
      <Button
        v-else-if="item.kind === 'version-available'"
        as="a"
        :href="item.available.url"
        variant="outline"
        size="sm"
        class="max-md:h-11"
        :aria-label="t('inbox.versionAvailable.notesOne', { version: item.available.version })"
      >
        <ExternalLink aria-hidden="true" />
        {{ t("inbox.versionAvailable.notes") }}
      </Button>
    </template>
  </ListRow>
</template>
