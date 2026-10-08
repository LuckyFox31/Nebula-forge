<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { GitCommitHorizontal, Info, KeyRound, Pencil, Plus, RefreshCw, Server, Trash2, TriangleAlert } from "@lucide/vue";
import { actionKey } from "../../../shared/activity";
import { type McpServer, serverType, TOKEN_EXAMPLE } from "../../../shared/mcp";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import McpServerDialog from "@/components/configurations/McpServerDialog.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useActionsStore } from "@/stores/actions";
import { useMcpStore } from "@/stores/mcp";

// The MCP servers of a level (ADR 0022): add, edit or remove one; its tokens are typed in its form and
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

/** Its tokens of Nebula, and how many have a value. */
function tokenCount(server: McpServer) {
  const tokens = server.variables.filter((variable) => variable.token);
  return { total: tokens.length, present: tokens.filter((variable) => variable.present).length };
}

onMounted(() => store.load(props.proto));
</script>

<template>
  <div class="grid gap-4">
    <div class="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm" role="note">
      <Info class="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
      <div class="grid gap-1">
        <p>{{ t(proto === null ? "mcp.everywhere" : "mcp.onProto") }}</p>
        <p class="text-muted-foreground">{{ t("mcp.tokensApart", { example: TOKEN_EXAMPLE }) }}</p>
        <p class="text-muted-foreground">{{ t(proto === null ? "mcp.tokensGlobal" : "mcp.tokensProto") }}</p>
      </div>
    </div>

    <Card class="gap-2 py-4 card-elevated">
      <CardHeader class="flex flex-wrap items-start justify-between gap-2">
        <div class="grid gap-1">
          <CardTitle class="flex items-center gap-2"><Server class="size-4" aria-hidden="true" />{{ t("mcp.title") }}</CardTitle>
          <CardDescription v-if="config" class="break-all font-mono text-xs">{{ config.path }}</CardDescription>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <Badge v-if="config && config.committed !== null && config.sha256 !== 'none'" variant="outline" class="gap-1" :class="config.committed ? 'text-muted-foreground' : 'border-warning/40 text-warning'">
            <GitCommitHorizontal aria-hidden="true" />
            {{ t(config.committed ? "claudeConfig.committed" : "claudeConfig.notCommitted") }}
          </Badge>
          <Button variant="outline" size="sm" @click="store.load(proto)"><RefreshCw />{{ t("common.refresh") }}</Button>
          <Button size="sm" :disabled="!config || config.error !== null" @click="add"><Plus />{{ t("mcp.add") }}</Button>
        </div>
      </CardHeader>
      <CardContent class="grid gap-3">
        <p v-if="store.error(proto)" class="text-sm text-destructive" role="alert">{{ store.error(proto) }}</p>
        <p v-if="config?.error" class="flex items-start gap-2 text-sm text-destructive" role="alert">
          <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {{ t("mcp.unreadable", { error: config.error }) }}
        </p>
        <div v-if="!config && !store.error(proto)" class="grid gap-2">
          <Skeleton v-for="index in 2" :key="index" class="h-16 w-full" />
        </div>
        <div v-else-if="config && config.servers.length === 0 && !config.error" class="grid justify-items-center gap-2 py-8 text-center">
          <Server class="size-8 text-muted-foreground" aria-hidden="true" />
          <p class="max-w-md text-sm text-muted-foreground">{{ t(proto === null ? "mcp.empty" : "mcp.protoEmpty") }}</p>
        </div>
        <ul v-else-if="config" class="grid gap-2">
          <li v-for="server in config.servers" :key="server.name" class="flex flex-wrap items-start justify-between gap-2 rounded-lg border p-3">
            <div class="grid min-w-0 flex-1 gap-1">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-mono text-sm font-medium wrap-anywhere">{{ server.name }}</span>
                <Badge variant="secondary">{{ t(`mcp.types.${serverType(server.config)}`, serverType(server.config)) }}</Badge>
                <Badge v-if="server.missing" variant="outline" class="gap-1 border-destructive/40 text-destructive" :title="t('mcp.missingHint')">
                  <TriangleAlert aria-hidden="true" />
                  {{ t("mcp.tokenMissing") }}
                </Badge>
                <Badge v-else-if="tokenCount(server).total" variant="outline" class="gap-1 text-muted-foreground">
                  <KeyRound aria-hidden="true" />
                  {{ t("mcp.tokensSet", { n: tokenCount(server).total }, tokenCount(server).total) }}
                </Badge>
              </div>
              <p class="font-mono text-xs text-muted-foreground wrap-anywhere">{{ target(server) }}</p>
              <p v-for="variable in server.variables.filter((entry) => !entry.present)" :key="variable.name" class="text-xs text-destructive">
                {{ t(variable.token ? "mcp.variableMissing" : "mcp.environmentMissing", { name: variable.name }) }}
              </p>
            </div>
            <div class="flex gap-1">
              <Button variant="ghost" size="icon-sm" :disabled="busy" :aria-label="t('mcp.editOne', { name: server.name })" :title="t('mcp.edit')" @click="edit(server)"><Pencil /></Button>
              <Button variant="ghost" size="icon-sm" class="text-destructive hover:text-destructive" :disabled="busy" :aria-label="t('mcp.removeOne', { name: server.name })" @click="askRemove(server)"><Trash2 /></Button>
            </div>
          </li>
        </ul>
      </CardContent>
    </Card>

    <p class="text-xs text-muted-foreground">{{ t("claudeConfig.restartHint") }}</p>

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
      <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-destructive" role="alert">
        <TriangleAlert class="size-4" aria-hidden="true" />
        {{ t("mcp.changed") }}
        <Button type="button" variant="outline" size="sm" @click="store.load(proto)"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
      </div>
    </ConfirmDialog>
  </div>
</template>
