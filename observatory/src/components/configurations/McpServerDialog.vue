<script setup lang="ts">
import { computed, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { KeyRound, LoaderCircle, Plus, RefreshCw, Save, Trash2, TriangleAlert, Undo2, X } from "@lucide/vue";
import { actionKey } from "../../../shared/activity";
import { MCP_NAME, MCP_TYPES, type McpServer, type McpServerConfig, type McpTokens, type McpType, referencedTokens, serverType, suggestedToken, TOKEN_EXAMPLE, tokenValueError } from "../../../shared/mcp";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogScrollContent, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useActionsStore } from "@/stores/actions";
import { useMcpStore } from "@/stores/mcp";

// Adds an MCP server to a level, or edits one (server): a command with its arguments and environment, or
// the URL of a remote one with its headers. A token is never written in a field: the field holds
// ${NEBULA_MCP_...}, and its value is typed below, sent once, and never shown again; only whether it is
// there. Saving expects the servers as they were read: changed meanwhile, it is refused, and they can be
// read again, what was typed kept but the tokens, forgotten once sent.
const open = defineModel<boolean>("open", { required: true });
const props = defineProps<{
  /** The Proto of the server; null for a global one. */
  proto: string | null;
  /** The server to edit; null to add one. */
  server: McpServer | null;
}>();

const { t } = useI18n();
const id = useId();
const store = useMcpStore();
const actions = useActionsStore();
const busy = computed(() => actions.running(actionKey({ action: "config-mcp-edit", proto: props.proto, service: null })));

interface Pair {
  key: string;
  value: string;
}

const name = ref("");
const type = ref<McpType>("stdio");
const command = ref("");
const args = ref("");
const url = ref("");
const pairs = ref<Pair[]>([]);
// The other keys of the server, kept as written: the form does not edit them.
const extra = ref<Record<string, unknown>>({});
// The tokens typed, by name; those to remove.
const typed = ref<Record<string, string>>({});
const removed = ref<Set<string>>(new Set());
const changed = ref(false);

function reset() {
  const config: McpServerConfig = props.server?.config ?? { type: "stdio", command: "" };
  const { type: _type, command: run, args: list, env, url: address, headers, ...rest } = config;
  name.value = props.server?.name ?? "";
  type.value = ((MCP_TYPES as readonly string[]).includes(serverType(config)) ? serverType(config) : "stdio") as McpType;
  command.value = run ?? "";
  args.value = (list ?? []).join("\n");
  url.value = address ?? "";
  pairs.value = Object.entries((type.value === "stdio" ? env : headers) ?? {}).map(([key, value]) => ({ key, value }));
  extra.value = rest;
  typed.value = {};
  removed.value = new Set();
  changed.value = false;
}

watch(open, (value) => {
  if (value) reset();
});

const remote = computed(() => type.value !== "stdio");

/** The server as the form gives it: empty lists and objects left out, the other keys kept. */
const built = computed<McpServerConfig>(() => {
  const fields = Object.fromEntries(pairs.value.filter((pair) => pair.key.trim() !== "").map((pair) => [pair.key.trim(), pair.value]));
  const lines = args.value.split("\n").filter((line) => line.trim() !== "");
  if (remote.value) {
    return { ...extra.value, type: type.value, url: url.value.trim(), ...(Object.keys(fields).length ? { headers: fields } : {}) };
  }
  return { ...extra.value, type: type.value, command: command.value.trim(), ...(lines.length ? { args: lines } : {}), ...(Object.keys(fields).length ? { env: fields } : {}) };
});

/** Whether a token has a value already, for this server or another one that shares it. */
function present(token: string): boolean {
  return (store.config(props.proto)?.servers ?? []).some((server) => server.variables.some((variable) => variable.name === token && variable.present));
}

/** The tokens the server references, each with what saving does to it. */
const tokens = computed(() =>
  referencedTokens(built.value).map((token) => ({
    name: token,
    present: present(token),
    removing: removed.value.has(token),
    error: typed.value[token] ? tokenValueError(typed.value[token]!) : null,
  })),
);

/** The keys whose value looks like a secret written as is: a token would keep it out of the configuration. */
function looksSecret(pair: Pair): boolean {
  return /token|secret|password|passwd|key|auth/i.test(pair.key) && pair.value.trim() !== "" && !pair.value.includes("${");
}

/** Puts a token in a field, under a name of its own: Bearer for an Authorization header. */
function useToken(pair: Pair) {
  const key = name.value.trim() || "server";
  if (remote.value && pair.key.trim().toLowerCase() === "authorization") pair.value = `Bearer \${${suggestedToken(key, "token")}}`;
  else pair.value = `\${${suggestedToken(key, pair.key || "token")}}`;
}

function toggleRemoved(token: string) {
  const next = new Set(removed.value);
  if (next.has(token)) next.delete(token);
  else {
    next.add(token);
    delete typed.value[token];
  }
  removed.value = next;
}

const taken = computed(() => props.server === null && (store.config(props.proto)?.servers ?? []).some((server) => server.name === name.value.trim()));

/** Why the form cannot be saved; "" when it can. */
const formError = computed(() => {
  if (props.server === null && !MCP_NAME.test(name.value.trim())) return t("mcp.invalidName");
  if (taken.value) return t("mcp.nameTaken");
  if (!remote.value && built.value.command === "") return t("mcp.needsCommand");
  if (remote.value && !/^https?:\/\/./.test(built.value.url ?? "")) return t("mcp.needsUrl");
  if (tokens.value.some((token) => token.error !== null)) return t("mcp.tokenNewline");
  return "";
});

async function save() {
  if (formError.value || busy.value) return;
  const given: McpTokens = {};
  for (const token of tokens.value) {
    if (token.removing) given[token.name] = null;
    else if (typed.value[token.name]) given[token.name] = typed.value[token.name]!;
  }
  changed.value = false;
  const serverName = props.server?.name ?? name.value.trim();
  const outcome = await store.change(props.proto, props.server === null ? "config-mcp-add" : "config-mcp-edit", serverName, built.value, given);
  // The tokens typed are forgotten as soon as they were sent.
  typed.value = {};
  if (outcome === "succeeded") open.value = false;
  else if (outcome === "changed") changed.value = true;
}

async function reload() {
  changed.value = false;
  await store.load(props.proto);
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogScrollContent class="sm:max-w-xl">
      <form class="grid gap-4" autocomplete="off" @submit.prevent="save">
        <DialogHeader>
          <DialogTitle>{{ server === null ? t("mcp.addTitle") : t("mcp.editTitle", { name: server.name }) }}</DialogTitle>
          <DialogDescription>{{ t(proto === null ? "mcp.dialogGlobal" : "mcp.dialogProto", { proto }) }}</DialogDescription>
        </DialogHeader>

        <div class="grid gap-4 sm:grid-cols-2">
          <div class="grid min-w-0 content-start gap-1.5">
            <Label :for="`${id}-name`">{{ t("mcp.name") }}</Label>
            <Input :id="`${id}-name`" v-model="name" :disabled="server !== null" autocapitalize="none" spellcheck="false" class="font-mono" placeholder="github" />
          </div>
          <div class="grid min-w-0 content-start gap-1.5">
            <Label :for="`${id}-type`">{{ t("mcp.type") }}</Label>
            <Select v-model="type">
              <SelectTrigger :id="`${id}-type`" class="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem v-for="choice in MCP_TYPES" :key="choice" :value="choice">{{ t(`mcp.types.${choice}`) }}</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <template v-if="!remote">
          <div class="grid gap-1.5">
            <Label :for="`${id}-command`">{{ t("mcp.command") }}</Label>
            <Input :id="`${id}-command`" v-model="command" autocapitalize="none" spellcheck="false" class="font-mono" placeholder="npx" />
          </div>
          <div class="grid gap-1.5">
            <Label :for="`${id}-args`">{{ t("mcp.args") }}</Label>
            <Textarea :id="`${id}-args`" v-model="args" rows="3" autocapitalize="none" spellcheck="false" class="font-mono text-sm" placeholder="-y&#10;@modelcontextprotocol/server-github" />
            <p class="text-xs text-muted-foreground">{{ t("mcp.argsHint") }}</p>
          </div>
        </template>
        <div v-else class="grid gap-1.5">
          <Label :for="`${id}-url`">{{ t("mcp.url") }}</Label>
          <Input :id="`${id}-url`" v-model="url" type="url" autocapitalize="none" spellcheck="false" class="font-mono" placeholder="https://mcp.example.com/mcp" />
        </div>

        <fieldset class="grid gap-2">
          <legend class="mb-1 text-sm font-medium">{{ t(remote ? "mcp.headers" : "mcp.env") }}</legend>
          <div v-for="(pair, index) in pairs" :key="index" class="grid gap-1">
            <!-- On a phone, the name above its value: both stay readable. -->
            <div class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)_auto]">
              <Input v-model="pair.key" :aria-label="t('mcp.key')" autocapitalize="none" spellcheck="false" class="col-span-2 font-mono text-sm sm:col-span-1" :placeholder="remote ? 'Authorization' : 'API_KEY'" />
              <Input v-model="pair.value" :aria-label="t('mcp.value')" autocapitalize="none" spellcheck="false" class="font-mono text-sm" />
              <Button type="button" variant="ghost" size="icon-sm" :aria-label="t('mcp.removeField', { key: pair.key })" @click="pairs.splice(index, 1)"><X /></Button>
            </div>
            <div v-if="!pair.value.includes('${NEBULA_MCP_')" class="flex flex-wrap items-center gap-2">
              <p v-if="looksSecret(pair)" class="flex items-center gap-1 text-xs text-warning"><TriangleAlert class="size-3.5" aria-hidden="true" />{{ t("mcp.looksSecret") }}</p>
              <Button type="button" variant="link" size="sm" class="h-auto p-0 text-xs" @click="useToken(pair)"><KeyRound />{{ t("mcp.useToken") }}</Button>
            </div>
          </div>
          <Button type="button" variant="outline" size="sm" class="justify-self-start" @click="pairs.push({ key: '', value: '' })"><Plus />{{ t(remote ? "mcp.addHeader" : "mcp.addEnv") }}</Button>
        </fieldset>

        <fieldset class="grid gap-2 rounded-lg border p-3">
          <legend class="px-1 text-sm font-medium">{{ t("mcp.tokens") }}</legend>
          <p class="text-xs text-muted-foreground">{{ t("mcp.tokensHint", { example: TOKEN_EXAMPLE }) }}</p>
          <p v-if="tokens.length === 0" class="text-sm text-muted-foreground">{{ t("mcp.noTokens", { example: TOKEN_EXAMPLE }) }}</p>
          <div v-for="token in tokens" :key="token.name" class="grid gap-1.5">
            <div class="flex flex-wrap items-center gap-2">
              <Label :for="`${id}-token-${token.name}`" class="font-mono text-xs wrap-anywhere">{{ token.name }}</Label>
              <Badge v-if="token.removing" variant="outline" class="text-destructive">{{ t("mcp.tokenRemoving") }}</Badge>
              <Badge v-else-if="typed[token.name]" variant="outline" class="text-primary">{{ t("mcp.tokenNew") }}</Badge>
              <Badge v-else-if="token.present" variant="secondary">{{ t("mcp.tokenSet") }}</Badge>
              <Badge v-else variant="outline" class="border-destructive/40 text-destructive">{{ t("mcp.tokenMissing") }}</Badge>
            </div>
            <div class="flex items-center gap-2">
              <Input
                :id="`${id}-token-${token.name}`"
                v-model="typed[token.name]"
                type="password"
                autocomplete="new-password"
                :disabled="token.removing"
                :placeholder="t(token.present ? 'mcp.tokenReplace' : 'mcp.tokenType')"
                :aria-invalid="token.error !== null"
              />
              <Button
                v-if="token.present"
                type="button"
                variant="ghost"
                size="icon-sm"
                :class="token.removing ? '' : 'text-destructive hover:text-destructive'"
                :aria-label="t(token.removing ? 'mcp.keepToken' : 'mcp.removeToken', { name: token.name })"
                :title="t(token.removing ? 'mcp.keepToken' : 'mcp.removeToken', { name: token.name })"
                @click="toggleRemoved(token.name)"
              >
                <Undo2 v-if="token.removing" />
                <Trash2 v-else />
              </Button>
            </div>
          </div>
        </fieldset>

        <p v-if="formError && (name !== '' || server !== null)" class="text-sm text-destructive" role="alert">{{ formError }}</p>
        <div v-if="changed" class="flex flex-wrap items-center gap-2 text-sm text-destructive" role="alert">
          <TriangleAlert class="size-4" aria-hidden="true" />
          {{ t("mcp.changed") }}
          <Button type="button" variant="outline" size="sm" @click="reload"><RefreshCw />{{ t("claudeConfig.reload") }}</Button>
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" @click="open = false">{{ t("common.cancel") }}</Button>
          <Button type="submit" :disabled="busy || formError !== ''">
            <LoaderCircle v-if="busy" class="animate-spin" />
            <Save v-else />
            {{ t(server === null ? "mcp.add" : "mcp.save") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogScrollContent>
  </Dialog>
</template>
