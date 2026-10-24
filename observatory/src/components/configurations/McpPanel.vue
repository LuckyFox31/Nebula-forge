<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { Lock, RefreshCw, Trash2, TriangleAlert } from "@lucide/vue";
import { actionKey } from "../../../shared/activity";
import { type McpServer, serverType, TOKEN_EXAMPLE } from "../../../shared/mcp";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import McpServerDialog from "@/components/configurations/McpServerDialog.vue";
import SideCard from "@/components/proto-page/SideCard.vue";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { tokenState } from "@/lib/configurations";
import { useActionsStore } from "@/stores/actions";
import { useMcpStore } from "@/stores/mcp";

// The MCP servers of a level (ADR 0022, spec #195, mockup Config-mcp and Proto-mcp), section 01 of the tab
// MCP & Plugins, with "Tokens stay apart" beside it: add, edit or remove one; its tokens are typed in its form and
// never shown again, only whether each one is there, and "Token missing" when one has no value, as after
// a restore. Global: in ~/.claude.json, for every session, the Pulsars included. Of a Proto: its
// .mcp.json, never committed by Nebula. A session reads a change once restarted: each one concerned
// shows "Restart needed", and nothing restarts by itself.
const props = defineProps<{
  /** The Proto of the servers; null for the global ones. */
  proto: string | null;
}>();

const { t } = useI18n();
const store = useMcpStore();
const actions = useActionsStore();
const config = computed(() => store.config(props.proto));
const busy = computed(() => actions.running(actionKey({ action: "config-mcp-edit", proto: props.proto, service: null })));
const editing = ref(false);
const edited = ref<McpServer | null>(null);
const removing = ref(false);
const chosen = ref<McpServer | null>(null);
const changed = ref(false);

function add() {
  edited.value = null;
  editing.value = true;
}

function edit(server: McpServer) {
  edited.value = server;
  editing.value = true;
}

function askRemove(server: McpServer) {
  chosen.value = server;
  changed.value = false;
  removing.value = true;
}

async function remove() {
  if (!chosen.value) return;
  const outcome = await store.change(props.proto, "config-mcp-remove", chosen.value.name, null);
  if (outcome === "succeeded") removing.value = false;
  else if (outcome === "changed") changed.value = true;
}

/** What the server runs or reaches: its command and arguments, or its URL. */
function target(server: McpServer): string {
  const { command, args = [], url } = server.config;
  return serverType(server.config) === "stdio" ? [command, ...args].join(" ") : (url ?? "");
}

/** On a Proto, the global servers: its session reads them too, edited on the page Configurations. */
const globals = computed(() => (props.proto === null ? [] : (store.config(null)?.servers ?? [])));

/** The tokens of a server as one chip: missing, n set, or none; the count of a set one. */
function tokens(server: McpServer) {
  const state = tokenState(server);
  return { kind: state.kind, count: state.kind === "none" ? 0 : state.count };
}

onMounted(() => {
  void store.load(props.proto);
  if (props.proto !== null) store.ensure(null);
});
</script>

<template>
  <TabColumns>
    <TabSection :id="`mcp-${proto ?? 'global'}`">
      <template #title><span class="mr-3 eq-label align-middle" aria-hidden="true">01</span>{{ t("mcp.title") }}</template>
      <template #meta>
        <span v-if="config" class="normal-case tracking-normal wrap-anywhere max-md:hidden">{{ proto === null ? "~/.claude.json" : ".mcp.json" }}</span>
      </template>
      <template #action>
        <Badge v-if="config && config.committed !== null && config.sha256 !== 'none'" :variant="config.committed ? 'outline' : 'warn'">
          {{ t(config.committed ? "claudeConfig.committed" : "claudeConfig.notCommittedShort") }}
        </Badge>
        <Button class="max-md:h-11" :disabled="!config || config.error !== null" @click="add">{{ t("mcp.add") }}</Button>
      </template>

      <p v-if="store.error(proto)" class="m-0 text-sm text-bad" role="alert">{{ store.error(proto) }}</p>
      <p v-if="config?.error" class="m-0 flex items-start gap-2 text-sm text-bad" role="alert">
        <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        {{ t("mcp.unreadable", { error: config.error }) }}
      </p>
      <div v-if="!config && !store.error(proto)" class="flex flex-col gap-2">
        <Skeleton v-for="index in 2" :key="index" class="h-14 w-full" />
      </div>
      <template v-else-if="config">
        <p v-if="config.servers.length === 0 && !config.error && globals.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">
          {{ t(proto === null ? "mcp.empty" : "mcp.protoEmpty") }}
        </p>
        <ul v-else class="m-0 list-none border-b border-line p-0">
          <li v-for="server in config.servers" :key="server.name" class="flex min-h-15 flex-wrap items-center gap-x-4 gap-y-3 border-t border-line py-2.5">
            <span class="flex min-w-0 flex-[1_1_260px] flex-col gap-1.5">
              <span class="flex flex-wrap items-center gap-2">
                <span class="font-display text-[15px] leading-none font-semibold wrap-anywhere">{{ server.name }}</span>
                <Badge variant="outline">{{ t(`mcp.types.${serverType(server.config)}`, serverType(server.config)) }}</Badge>
              </span>
              <span v-if="!server.missing" class="truncate font-mono text-xs text-faint" :title="target(server)">{{ target(server) }}</span>
              <span v-for="variable in server.variables.filter((entry) => !entry.present)" :key="variable.name" class="text-xs text-warn">
                {{ t(variable.token ? "mcp.variableMissing" : "mcp.environmentMissing", { name: variable.name }) }}
              </span>
            </span>
            <Badge v-if="tokens(server).kind === 'missing'" variant="warn" :title="t('mcp.missingHint')">{{ t("mcp.tokenMissing") }}</Badge>
            <Badge v-else-if="tokens(server).kind === 'set'" variant="ok">{{ t("mcp.tokensSet", { n: tokens(server).count }, tokens(server).count) }}</Badge>
            <Badge v-else variant="outline">{{ t("mcp.noToken") }}</Badge>
            <span class="flex items-center gap-1 max-md:ml-auto">
              <Button
                :variant="server.missing ? 'default' : 'outline'"
                size="sm"
                class="h-8 max-md:h-11"
                :disabled="busy"
                :aria-label="t('mcp.editOne', { name: server.name })"
                @click="edit(server)"
              >
                {{ server.missing ? t("mcp.tokenType") : t("mcp.edit") }}
              </Button>
              <Button variant="ghost" size="icon" class="max-md:size-11" :disabled="busy" :aria-label="t('mcp.removeOne', { name: server.name })" @click="askRemove(server)">
                <Trash2 />
              </Button>
            </span>
          </li>
          <!-- On a Proto, the global servers its session reads too, dimmed: edited on the page Configurations. -->
          <li v-for="server in globals" :key="`global-${server.name}`" class="flex min-h-15 flex-wrap items-center gap-x-4 gap-y-3 border-t border-line py-2.5">
            <span class="flex min-w-0 flex-[1_1_260px] flex-col gap-1.5">
              <span class="font-display text-[15px] leading-none font-semibold text-mute wrap-anywhere">{{ server.name }}</span>
              <span class="font-mono text-xs text-faint">{{ t("mcp.globalReach") }}</span>
            </span>
            <Badge variant="outline">{{ t("mcp.global") }}</Badge>
          </li>
        </ul>
      </template>
    </TabSection>

    <template #aside>
      <SideCard :id="`mcp-tokens-${proto ?? 'global'}`" :title="t('mcp.tokensApartTitle')">
        <template #icon><Lock class="size-4.5 text-highlight" aria-hidden="true" /></template>
        <p class="m-0 text-[13px] leading-relaxed text-mute">{{ t("mcp.tokensApart", { example: TOKEN_EXAMPLE }) }}</p>
        <p class="m-0 text-[13px] leading-relaxed text-mute">{{ t(proto === null ? "mcp.tokensGlobal" : "mcp.tokensProto") }}</p>
      </SideCard>
    </template>

    <McpServerDialog v-model:open="editing" :proto="proto" :server="edited" />

    <ConfirmDialog
      v-model:open="removing"
      destructive
      :title="t('mcp.removeTitle', { name: chosen?.name ?? '' })"
      :description="t(proto === null ? 'mcp.removeDescription' : 'mcp.removeProtoDescription', { proto })"
      :confirm="t('mcp.remove')"
      :busy="busy"
      @confirm="remove"
    >
      <template #icon><Trash2 /></template>
      <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-bad" role="alert">
        <TriangleAlert class="size-4" aria-hidden="true" />
        {{ t("mcp.changed") }}
        <Button type="button" variant="outline" size="sm" @click="store.load(proto)"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
      </div>
    </ConfirmDialog>
  </TabColumns>
</template>
