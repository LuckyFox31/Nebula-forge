<script setup lang="ts">
import { computed, ref, type Component } from "vue";
import { useEventListener } from "@vueuse/core";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import { CircleUser, Languages, Monitor, Moon, Sun } from "@lucide/vue";
import LiveDot from "@/components/LiveDot.vue";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from "@/components/ui/command";
import { LOCALE_NAMES, LOCALES, setLocale } from "@/i18n";
import { ICONS } from "@/lib/icons";
import { SECTIONS } from "@/lib/navigation";
import { PROTO_TABS, type ProtoTabId } from "@/lib/proto-tabs";
import { THEMES, useTheme } from "@/lib/theme";
import { useProtosStore } from "@/stores/protos";

// The command palette, on ⌘K or Ctrl+K, or the search at the head of every page: to go to a page (the
// page Account included) or a Proto, or change the theme or the language. It only navigates: it never
// runs an action on a Proto.
const open = defineModel<boolean>("open", { default: false });
const { t } = useI18n();
const router = useRouter();
const route = useRoute();
// The tabs of the Proto open, to go from one to the other.
const currentProto = computed(() => (typeof route.params.name === "string" ? route.params.name : null));
/** The icon of each tab of a Proto, in the palette alone (the tabs of the page have none). */
const TAB_ICONS: Record<ProtoTabId, Component> = {
  overview: ICONS.overview,
  services: ICONS.logs,
  previews: ICONS.preview,
  pulsars: ICONS.pulsar,
  volumes: ICONS.volume,
  sharing: ICONS.sharing,
  variables: ICONS.variables,
  charts: ICONS.charts,
  configurations: ICONS.configurations,
};
const TABS = PROTO_TABS.map((tab) => ({ route: tab.route, label: `proto.tabs.${tab.id}`, icon: TAB_ICONS[tab.id] }));
const protos = useProtosStore();
const { store: theme } = useTheme();
const themeIcons = { light: Sun, dark: Moon, auto: Monitor };
const search = ref("");

useEventListener("keydown", (event: KeyboardEvent) => {
  if (event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey)) {
    event.preventDefault();
    open.value = !open.value;
  }
});

function go(to: Parameters<typeof router.push>[0]) {
  open.value = false;
  void router.push(to);
}

function apply(change: () => void) {
  change();
  open.value = false;
}
</script>

<template>
  <CommandDialog v-model:open="open" :title="t('palette.open')" :description="t('palette.placeholder')">
    <CommandInput v-model="search" :placeholder="t('palette.placeholder')" />
    <CommandList>
      <CommandEmpty>{{ t("palette.empty") }}</CommandEmpty>
      <CommandGroup :heading="t('palette.pages')">
        <CommandItem v-for="section in SECTIONS" :key="section.route" :value="`page-${section.route}`" @select="go({ name: section.route })">
          <component :is="section.icon" />
          {{ t(section.label) }}
        </CommandItem>
        <CommandItem value="page-account" @select="go({ name: 'account' })">
          <CircleUser />
          {{ t("account.label") }}
        </CommandItem>
      </CommandGroup>
      <CommandGroup v-if="protos.protos?.length" :heading="t('palette.protos')">
        <CommandItem
          v-for="proto in protos.protos"
          :key="proto.name"
          :value="`proto-${proto.name}`"
          @select="go({ name: 'proto', params: { name: proto.name } })"
        >
          <LiveDot :state="proto.error ? 'unreadable' : proto.status" />
          {{ proto.name }}
        </CommandItem>
      </CommandGroup>
      <CommandGroup v-if="currentProto" :heading="currentProto">
        <CommandItem v-for="tab in TABS" :key="tab.route" :value="`tab-${tab.route}`" @select="go({ name: tab.route, params: { name: currentProto } })">
          <component :is="tab.icon" />
          {{ t(tab.label) }}
        </CommandItem>
      </CommandGroup>
      <CommandSeparator />
      <CommandGroup :heading="t('palette.settings')">
        <CommandItem v-for="choice in THEMES" :key="choice" :value="`theme-${choice}`" @select="apply(() => (theme = choice))">
          <component :is="themeIcons[choice]" />
          {{ t("palette.themeTo", { theme: t(`theme.${choice}`) }) }}
        </CommandItem>
        <CommandItem v-for="code in LOCALES" :key="code" :value="`language-${code}`" @select="apply(() => setLocale(code))">
          <Languages />
          {{ t("palette.languageTo", { language: LOCALE_NAMES[code] }) }}
        </CommandItem>
      </CommandGroup>
    </CommandList>
  </CommandDialog>
</template>
