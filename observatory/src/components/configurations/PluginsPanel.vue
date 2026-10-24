<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, Search, Trash2, TriangleAlert, X } from "@lucide/vue";
import { actionKey } from "../../../shared/activity";
import { type AvailablePlugin, type InstalledPlugin, type Marketplace, newerVersion } from "../../../shared/plugins";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import ListPager from "@/components/ListPager.vue";
import { MonoLabel } from "@/components/equinox";
import SideCard from "@/components/proto-page/SideCard.vue";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { useActionsStore } from "@/stores/actions";
import { updatablePlugins } from "@/lib/configurations";
import { matches, paginate } from "@/lib/search";
import { usePluginsStore } from "@/stores/plugins";

// The marketplaces and plugins of a level (spec #195, mockup Config-mcp and Proto-mcp), section 02 of the tab
// MCP & Plugins: the installed plugins, then the available ones in cards with a search, the marketplaces in
// a card beside them. An installed plugin shows its version and marketplace, and the version its marketplace
// offers when it differs ("1.3.1 AVAILABLE", read in the clone of the marketplace on the server, never on
// GitHub; an update installs it). Through claude plugin: add a marketplace (a repository of GitHub,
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

/** The installed plugins an update would change. */
const updates = computed(() => updatablePlugins(config.value?.plugins ?? []).length);

/** Whether the Proto declares any marketplace or plugin, in a file it may commit. */
const declares = computed(() => (config.value?.marketplaces.length ?? 0) + (config.value?.plugins.length ?? 0) > 0);

onMounted(() => store.load(props.proto));
</script>

<template>
  <TabSection :id="id">
    <template #title><span class="mr-3 eq-label align-middle" aria-hidden="true">02</span>{{ t("plugins.title") }}</template>
    <template #meta>
      <span v-if="config" class="normal-case tracking-normal wrap-anywhere max-md:hidden">{{ proto === null ? "~/.claude/settings.json" : ".claude/settings.json" }}</span>
    </template>
    <template #action>
      <Badge v-if="config && config.committed !== null && declares" :variant="config.committed ? 'outline' : 'warn'">
        {{ t(config.committed ? "claudeConfig.committed" : "claudeConfig.notCommittedShort") }}
      </Badge>
    </template>

    <p v-if="store.error(proto)" class="m-0 text-sm text-bad" role="alert">{{ store.error(proto) }}</p>
    <p v-if="config?.error" class="m-0 flex items-start gap-2 text-sm text-bad" role="alert">
      <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span class="wrap-anywhere">{{ t("plugins.unreadable", { error: config.error }) }}</span>
    </p>

    <TabColumns>
      <div class="flex flex-col gap-3">
        <div class="flex flex-wrap items-baseline gap-3">
          <MonoLabel as="h3" class="m-0">{{ t("plugins.installed") }}</MonoLabel>
          <span v-if="updates" class="font-mono text-xs text-highlight">{{ t("plugins.updates", { n: updates }, updates) }}</span>
        </div>
        <div v-if="!config && !store.error(proto)" class="flex flex-col gap-2">
          <Skeleton v-for="index in 2" :key="index" class="h-15 w-full" />
        </div>
        <p v-else-if="config && config.plugins.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">
          {{ t(proto === null ? "plugins.empty" : "plugins.protoEmpty") }}
        </p>
        <ul v-else-if="config" class="m-0 list-none border-b border-line p-0">
          <li v-for="plugin in config.plugins" :key="plugin.id" class="flex min-h-15 flex-wrap items-center gap-x-4 gap-y-3 border-t border-line py-2.5">
            <span class="flex min-w-0 flex-[1_1_300px] flex-col gap-1.5">
              <span class="flex flex-wrap items-center gap-2">
                <span class="font-display text-[15px] leading-none font-semibold wrap-anywhere" :class="plugin.enabled ? '' : 'text-mute'">{{ plugin.name }}</span>
                <span class="font-mono text-xs text-faint">{{ plugin.version ? `${plugin.version} · ` : "" }}{{ plugin.marketplace }}</span>
                <Badge v-if="newerVersion(plugin)" variant="highlight" :title="t('plugins.availableHint', { version: newerVersion(plugin) })">
                  {{ t("plugins.availableVersion", { version: newerVersion(plugin) }) }}
                </Badge>
                <Badge v-if="!plugin.enabled" variant="outline">{{ t("plugins.disabled") }}</Badge>
              </span>
              <span v-if="plugin.skills.length" class="text-[13px] text-mute wrap-anywhere">
                {{ t("plugins.skills", { skills: plugin.skills.join(", ") }, plugin.skills.length) }}
              </span>
              <span v-if="plugin.duplicates.length" class="text-xs text-warn" role="note">
                {{ t("plugins.duplicates", { skills: plugin.duplicates.join(", ") }, plugin.duplicates.length) }}
              </span>
            </span>
            <span class="flex items-center gap-2 max-md:ml-auto">
              <Button
                v-if="newerVersion(plugin)"
                variant="outline"
                size="sm"
                class="h-8 max-md:h-11"
                :disabled="busy"
                :aria-label="t('plugins.updateOne', { name: plugin.id })"
                @click="store.act(proto, 'config-plugin-update', plugin.id)"
              >
                {{ t("plugins.update") }}
              </Button>
              <Switch
                :model-value="plugin.enabled"
                :disabled="busy"
                :aria-label="t(plugin.enabled ? 'plugins.disableOne' : 'plugins.enableOne', { name: plugin.id })"
                @update:model-value="(enabled: boolean) => setEnabled(plugin, enabled)"
              />
              <Button
                variant="ghost"
                size="icon"
                class="max-md:size-11"
                :disabled="busy"
                :aria-label="t('plugins.uninstallOne', { name: plugin.id })"
                @click="uninstalling = plugin"
              >
                <Trash2 />
              </Button>
            </span>
          </li>
        </ul>

        <section v-if="config && config.available.length" class="mt-3 flex flex-col gap-3" :aria-labelledby="`${id}-available`">
          <div class="flex flex-wrap items-center gap-3">
            <MonoLabel :id="`${id}-available`" as="h3" class="m-0">{{ t("plugins.available") }}</MonoLabel>
            <span class="font-mono text-xs text-faint tabular-nums" aria-live="polite">
              {{ t("plugins.availableCount", { shown: matching.length, total: config.available.length }) }}
            </span>
            <div class="relative w-full sm:ml-auto sm:max-w-[300px]">
              <Label :for="`${id}-search`" class="sr-only">{{ t("plugins.search") }}</Label>
              <Search class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-faint" aria-hidden="true" />
              <Input
                :id="`${id}-search`"
                v-model="query"
                type="search"
                class="pl-9 max-md:h-11"
                autocapitalize="none"
                autocomplete="off"
                spellcheck="false"
                :placeholder="t('plugins.searchPlaceholder')"
              />
            </div>
          </div>
          <p v-if="matching.length === 0" class="m-0 text-sm text-mute">{{ t("plugins.noMatch", { query: query.trim() }) }}</p>
          <ul v-else class="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-3 p-0">
            <li v-for="plugin in visible.items" :key="plugin.id" class="flex flex-col gap-2 rounded-[14px] bg-raise p-3.5 shadow-[inset_0_0_0_1px_var(--line)]">
              <span class="flex items-center gap-2">
                <span class="min-w-0 font-display text-sm leading-tight font-semibold wrap-anywhere">{{ plugin.name }}</span>
                <span v-if="plugin.version" class="ml-auto font-mono text-[11px] text-faint">{{ plugin.version }}</span>
              </span>
              <span class="font-mono text-[11px] text-faint wrap-anywhere">{{ plugin.marketplace }}</span>
              <span class="flex-1 text-[13px] leading-snug text-mute wrap-anywhere">{{ plugin.description }}</span>
              <span v-if="plugin.duplicates.length" class="text-xs text-warn" role="note">
                {{ t("plugins.duplicates", { skills: plugin.duplicates.join(", ") }, plugin.duplicates.length) }}
              </span>
              <Button
                size="sm"
                variant="outline"
                class="h-8 self-start max-md:h-11"
                :disabled="busy"
                :aria-label="t('plugins.installOne', { name: plugin.id })"
                @click="install(plugin)"
              >
                {{ t("plugins.install") }}
              </Button>
            </li>
          </ul>
          <ListPager :page="visible.page" :pages="visible.pages" @update:page="(next: number) => (page = next)" />
        </section>
        <p v-else-if="config && config.marketplaces.length" class="m-0 text-xs text-mute">{{ t("plugins.noneAvailable") }}</p>
      </div>

      <template #aside>
        <SideCard :id="`${id}-marketplaces`" :title="t('plugins.marketplaces')">
          <template #aside>
            <LoaderCircle v-if="store.loading(proto)" class="size-4 animate-spin text-faint" aria-hidden="true" />
          </template>
          <p v-if="config && config.marketplaces.length === 0" class="m-0 text-[13px] text-mute">
            {{ t(proto === null ? "plugins.noMarketplace" : "plugins.protoNoMarketplace") }}
          </p>
          <ul v-else-if="config" class="m-0 list-none p-0">
            <li
              v-for="(marketplace, index) in config.marketplaces"
              :key="marketplace.name"
              class="flex min-h-13 items-center gap-3 py-2"
              :class="{ 'border-t border-line': index > 0 }"
            >
              <span class="flex min-w-0 flex-1 flex-col gap-1">
                <span class="flex flex-wrap items-center gap-2">
                  <span class="text-sm font-medium wrap-anywhere">{{ marketplace.name }}</span>
                  <Badge v-if="marketplace.ref" variant="outline" class="normal-case">{{ t("plugins.pinnedOn", { ref: marketplace.ref }) }}</Badge>
                </span>
                <span class="font-mono text-xs text-faint wrap-anywhere">{{ origin(marketplace) }}</span>
              </span>
              <Button
                variant="ghost"
                size="icon"
                class="max-md:size-11"
                :disabled="busy"
                :aria-label="t('plugins.removeMarketplaceOne', { name: marketplace.name })"
                @click="removingMarketplace = marketplace"
              >
                <X />
              </Button>
            </li>
          </ul>
          <form class="flex flex-col gap-3.5" @submit.prevent="addMarketplace">
            <MonoLabel as="label" :for="`${id}-address`">{{ t("plugins.address") }}</MonoLabel>
            <Input
              :id="`${id}-address`"
              v-model="address"
              type="text"
              inputmode="url"
              autocapitalize="none"
              autocomplete="off"
              spellcheck="false"
              class="max-md:h-11"
              :placeholder="t('plugins.addressPlaceholder')"
            />
            <div class="flex gap-2">
              <Label :for="`${id}-ref`" class="sr-only">{{ t("plugins.ref") }}</Label>
              <Input
                :id="`${id}-ref`"
                v-model="pinned"
                type="text"
                autocapitalize="none"
                autocomplete="off"
                spellcheck="false"
                class="min-w-0 flex-1 max-md:h-11"
                :placeholder="t('plugins.refPlaceholder')"
              />
              <Button type="submit" variant="outline" class="max-md:h-11" :disabled="busy || address.trim() === ''">{{ t("plugins.addMarketplace") }}</Button>
            </div>
          </form>
          <p class="m-0 text-xs leading-normal text-faint">{{ t("plugins.addressHint") }}</p>
        </SideCard>
      </template>
    </TabColumns>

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
  </TabSection>
</template>
