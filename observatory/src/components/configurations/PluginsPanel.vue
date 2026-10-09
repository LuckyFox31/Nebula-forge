<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ArrowUpCircle, CloudDownload, GitCommitHorizontal, Info, Plug, Plus, RefreshCw, Search, Store, Trash2, TriangleAlert } from "@lucide/vue";
import { actionKey } from "../../../shared/activity";
import type { AvailablePlugin, InstalledPlugin, Marketplace } from "../../../shared/plugins";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import ListPager from "@/components/ListPager.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { useActionsStore } from "@/stores/actions";
import { matches, paginate } from "@/lib/search";
import { usePluginsStore } from "@/stores/plugins";

// The marketplaces and plugins of a level, through claude plugin: add a marketplace (a repository of GitHub,
// maybe pinned on a ref) or remove one with its plugins; install, enable, disable, update or uninstall a
// plugin. A plugin whose Skills are also copied as Skills warns that Claude would show them twice. Global:
// at the scope user, for every session, the Pulsars included. Of a Proto: declared in its
// .claude/settings.json, never committed by Nebula. A session loads a change once restarted: each one
// concerned shows "Restart needed", and nothing restarts by itself, as the MCP servers above it tell.
const props = defineProps<{
  /** The Proto of the plugins; null for the global ones. */
  proto: string | null;
}>();

const { t } = useI18n();
const store = usePluginsStore();
const actions = useActionsStore();
const config = computed(() => store.config(props.proto));
const busy = computed(() => actions.running(actionKey({ action: "config-plugin-install", proto: props.proto, service: null })));
const id = `plugins-${props.proto ?? "global"}`;
const address = ref("");
const pinned = ref("");
const removingMarketplace = ref<Marketplace | null>(null);
const uninstalling = ref<InstalledPlugin | null>(null);

async function addMarketplace() {
  if (address.value.trim() === "") return;
  if (await store.addMarketplace(props.proto, address.value.trim(), pinned.value.trim() || null)) {
    address.value = "";
    pinned.value = "";
  }
}

async function removeMarketplace() {
  if (removingMarketplace.value && (await store.act(props.proto, "config-marketplace-remove", removingMarketplace.value.name))) {
    removingMarketplace.value = null;
  }
}

async function uninstall() {
  if (uninstalling.value && (await store.act(props.proto, "config-plugin-uninstall", uninstalling.value.id))) uninstalling.value = null;
}

function install(plugin: AvailablePlugin) {
  return store.act(props.proto, "config-plugin-install", plugin.id);
}

function setEnabled(plugin: InstalledPlugin, enabled: boolean) {
  return store.act(props.proto, enabled ? "config-plugin-enable" : "config-plugin-disable", plugin.id);
}

/** Where a marketplace comes from: its repository, or its source as declared. */
function origin(marketplace: Marketplace): string {
  return marketplace.repository ?? JSON.stringify(marketplace.source);
}

/** How many available plugins a page shows: a marketplace may offer dozens. */
const PAGE_SIZE = 10;
const query = ref("");
const page = ref(1);
const matching = computed(() =>
  (config.value?.available ?? []).filter((plugin) => matches([plugin.name, plugin.description, plugin.marketplace], query.value)),
);
const visible = computed(() => paginate(matching.value, page.value, PAGE_SIZE));
watch(query, () => (page.value = 1));

/** Whether the Proto declares any marketplace or plugin, in a file it may commit. */
const declares = computed(() => (config.value?.marketplaces.length ?? 0) + (config.value?.plugins.length ?? 0) > 0);

onMounted(() => store.load(props.proto));
</script>

<template>
  <div class="grid gap-4">
    <div class="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm" role="note">
      <Info class="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
      <p>{{ t(proto === null ? "plugins.everywhere" : "plugins.onProto") }}</p>
    </div>

    <p v-if="store.error(proto)" class="text-sm text-destructive" role="alert">{{ store.error(proto) }}</p>
    <p v-if="config?.error" class="flex items-start gap-2 text-sm text-destructive" role="alert">
      <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span class="wrap-anywhere">{{ t("plugins.unreadable", { error: config.error }) }}</span>
    </p>

    <Card class="gap-2 py-4 card-elevated">
      <CardHeader class="flex flex-wrap items-start justify-between gap-2">
        <div class="grid gap-1">
          <CardTitle class="flex items-center gap-2"><Store class="size-4" aria-hidden="true" />{{ t("plugins.marketplaces") }}</CardTitle>
          <CardDescription v-if="config" class="break-all font-mono text-xs">{{ config.settings }}</CardDescription>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <Badge v-if="config && config.committed !== null && declares" variant="outline" class="gap-1" :class="config.committed ? 'text-muted-foreground' : 'border-warning/40 text-warning'">
            <GitCommitHorizontal aria-hidden="true" />
            {{ t(config.committed ? "claudeConfig.committed" : "claudeConfig.notCommitted") }}
          </Badge>
          <Button variant="outline" size="sm" :disabled="store.loading(proto)" @click="store.load(proto)">
            <RefreshCw :class="{ 'animate-spin': store.loading(proto) }" />{{ t("common.refresh") }}
          </Button>
        </div>
      </CardHeader>
      <CardContent class="grid gap-3">
        <form class="grid gap-2 sm:grid-cols-[1fr_10rem_auto] sm:items-end" @submit.prevent="addMarketplace">
          <div class="grid gap-1">
            <Label :for="`${id}-address`">{{ t("plugins.address") }}</Label>
            <Input :id="`${id}-address`" v-model="address" type="text" inputmode="url" autocapitalize="none" autocomplete="off" spellcheck="false" :placeholder="t('plugins.addressPlaceholder')" />
          </div>
          <div class="grid gap-1">
            <Label :for="`${id}-ref`">{{ t("plugins.ref") }}</Label>
            <Input :id="`${id}-ref`" v-model="pinned" type="text" autocapitalize="none" autocomplete="off" spellcheck="false" :placeholder="t('plugins.refPlaceholder')" />
          </div>
          <Button type="submit" :disabled="busy || address.trim() === ''"><Plus />{{ t("plugins.addMarketplace") }}</Button>
        </form>
        <p class="text-xs text-muted-foreground">{{ t("plugins.addressHint") }}</p>

        <div v-if="!config && !store.error(proto)" class="grid gap-2">
          <Skeleton class="h-12 w-full" />
        </div>
        <p v-else-if="config && config.marketplaces.length === 0" class="text-sm text-muted-foreground">
          {{ t(proto === null ? "plugins.noMarketplace" : "plugins.protoNoMarketplace") }}
        </p>
        <ul v-else-if="config" class="grid gap-2">
          <li v-for="marketplace in config.marketplaces" :key="marketplace.name" class="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
            <div class="grid min-w-0 flex-1 gap-1">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-mono text-sm font-medium wrap-anywhere">{{ marketplace.name }}</span>
                <Badge v-if="marketplace.ref" variant="secondary">{{ t("plugins.pinnedOn", { ref: marketplace.ref }) }}</Badge>
              </div>
              <p class="font-mono text-xs text-muted-foreground wrap-anywhere">{{ origin(marketplace) }}</p>
            </div>
            <Button
              variant="ghost"
              size="icon-sm"
              class="text-destructive hover:text-destructive"
              :disabled="busy"
              :aria-label="t('plugins.removeMarketplaceOne', { name: marketplace.name })"
              @click="removingMarketplace = marketplace"
            >
              <Trash2 />
            </Button>
          </li>
        </ul>
      </CardContent>
    </Card>

    <Card class="gap-2 py-4 card-elevated">
      <CardHeader>
        <CardTitle class="flex items-center gap-2"><Plug class="size-4" aria-hidden="true" />{{ t("plugins.title") }}</CardTitle>
      </CardHeader>
      <CardContent class="grid gap-3">
        <div v-if="!config && !store.error(proto)" class="grid gap-2">
          <Skeleton v-for="index in 2" :key="index" class="h-16 w-full" />
        </div>
        <p v-else-if="config && config.plugins.length === 0" class="text-sm text-muted-foreground">
          {{ t(proto === null ? "plugins.empty" : "plugins.protoEmpty") }}
        </p>
        <ul v-else-if="config" class="grid gap-2">
          <li v-for="plugin in config.plugins" :key="plugin.id" class="grid gap-2 rounded-lg border p-3">
            <div class="flex flex-wrap items-start justify-between gap-2">
              <div class="grid min-w-0 flex-1 gap-1">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="font-mono text-sm font-medium wrap-anywhere">{{ plugin.name }}</span>
                  <Badge variant="outline" class="text-muted-foreground">{{ plugin.marketplace }}</Badge>
                  <Badge v-if="plugin.version" variant="secondary">{{ plugin.version }}</Badge>
                  <Badge v-if="!plugin.enabled" variant="outline" class="text-muted-foreground">{{ t("plugins.disabled") }}</Badge>
                </div>
                <p v-if="plugin.skills.length" class="text-xs text-muted-foreground wrap-anywhere">
                  {{ t("plugins.skills", { skills: plugin.skills.join(", ") }, plugin.skills.length) }}
                </p>
              </div>
              <div class="flex items-center gap-1">
                <Switch
                  :model-value="plugin.enabled"
                  :disabled="busy"
                  :aria-label="t(plugin.enabled ? 'plugins.disableOne' : 'plugins.enableOne', { name: plugin.id })"
                  :title="t(plugin.enabled ? 'plugins.disable' : 'plugins.enable')"
                  @update:model-value="(enabled: boolean) => setEnabled(plugin, enabled)"
                />
                <Button variant="ghost" size="icon-sm" :disabled="busy" :aria-label="t('plugins.updateOne', { name: plugin.id })" :title="t('plugins.update')" @click="store.act(proto, 'config-plugin-update', plugin.id)">
                  <ArrowUpCircle />
                </Button>
                <Button variant="ghost" size="icon-sm" class="text-destructive hover:text-destructive" :disabled="busy" :aria-label="t('plugins.uninstallOne', { name: plugin.id })" @click="uninstalling = plugin">
                  <Trash2 />
                </Button>
              </div>
            </div>
            <p v-if="plugin.duplicates.length" class="flex items-start gap-2 text-xs text-warning" role="note">
              <TriangleAlert class="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              {{ t("plugins.duplicates", { skills: plugin.duplicates.join(", ") }, plugin.duplicates.length) }}
            </p>
          </li>
        </ul>

        <section v-if="config && config.available.length" class="grid gap-3 pt-2" :aria-labelledby="`${id}-available`">
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <h3 :id="`${id}-available`" class="text-sm font-medium">{{ t("plugins.available") }}</h3>
            <p class="text-xs text-muted-foreground tabular-nums" aria-live="polite">{{ t("plugins.results", { n: matching.length }, matching.length) }}</p>
          </div>
          <div class="relative">
            <Label :for="`${id}-search`" class="sr-only">{{ t("plugins.search") }}</Label>
            <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input
              :id="`${id}-search`"
              v-model="query"
              type="search"
              class="pl-8"
              autocapitalize="none"
              autocomplete="off"
              spellcheck="false"
              :placeholder="t('plugins.searchPlaceholder')"
            />
          </div>
          <p v-if="matching.length === 0" class="text-sm text-muted-foreground">{{ t("plugins.noMatch", { query: query.trim() }) }}</p>
          <ul v-else class="grid gap-2">
            <li v-for="plugin in visible.items" :key="plugin.id" class="grid gap-2 rounded-lg border border-dashed p-3">
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div class="grid min-w-0 flex-1 gap-1">
                  <div class="flex flex-wrap items-center gap-2">
                    <span class="font-mono text-sm font-medium wrap-anywhere">{{ plugin.name }}</span>
                    <Badge variant="outline" class="text-muted-foreground">{{ plugin.marketplace }}</Badge>
                  </div>
                  <p v-if="plugin.description" class="text-xs text-muted-foreground wrap-anywhere">{{ plugin.description }}</p>
                </div>
                <Button size="sm" variant="outline" :disabled="busy" :aria-label="t('plugins.installOne', { name: plugin.id })" @click="install(plugin)">
                  <CloudDownload />{{ t("plugins.install") }}
                </Button>
              </div>
              <p v-if="plugin.duplicates.length" class="flex items-start gap-2 text-xs text-warning" role="note">
                <TriangleAlert class="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                {{ t("plugins.duplicates", { skills: plugin.duplicates.join(", ") }, plugin.duplicates.length) }}
              </p>
            </li>
          </ul>
          <ListPager :page="visible.page" :pages="visible.pages" @update:page="(next: number) => (page = next)" />
        </section>
        <p v-else-if="config && config.marketplaces.length" class="text-xs text-muted-foreground">{{ t("plugins.noneAvailable") }}</p>
      </CardContent>
    </Card>

    <ConfirmDialog
      :open="removingMarketplace !== null"
      destructive
      :title="t('plugins.removeMarketplaceTitle', { name: removingMarketplace?.name ?? '' })"
      :description="t('plugins.removeMarketplaceDescription')"
      :confirm="t('plugins.remove')"
      :busy="busy"
      @update:open="(open: boolean) => !open && (removingMarketplace = null)"
      @confirm="removeMarketplace"
    >
      <template #icon><Trash2 /></template>
    </ConfirmDialog>

    <ConfirmDialog
      :open="uninstalling !== null"
      destructive
      :title="t('plugins.uninstallTitle', { name: uninstalling?.id ?? '' })"
      :description="t(proto === null ? 'plugins.uninstallDescription' : 'plugins.uninstallProtoDescription', { proto })"
      :confirm="t('plugins.uninstall')"
      :busy="busy"
      @update:open="(open: boolean) => !open && (uninstalling = null)"
      @confirm="uninstall"
    >
      <template #icon><Trash2 /></template>
    </ConfirmDialog>
  </div>
</template>
