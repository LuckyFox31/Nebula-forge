<script setup lang="ts">
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { ChevronRight } from "@lucide/vue";
import LiveDot from "@/components/LiveDot.vue";
import NebulaLogo from "@/components/NebulaLogo.vue";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import {
  Sidebar,
  SidebarContent,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuAction,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarMenuSub,
  SidebarMenuSubButton,
  SidebarMenuSubItem,
  SidebarRail,
  useSidebar,
} from "@/components/ui/sidebar";
import { ICONS } from "@/lib/icons";
import { SECTIONS } from "@/lib/navigation";
import { useProtosStore } from "@/stores/protos";

// The sidebar: the logo, then every section, the Protos unfolded with their status. It folds to its
// icons on a computer, kept on the Device; on a phone it is a drawer, closed at each page.
const { t } = useI18n();
const route = useRoute();
const protos = useProtosStore();
const { isMobile, setOpenMobile } = useSidebar();

const overview = SECTIONS[0]!;
const others = SECTIONS.filter((section) => section.route !== "overview" && section.route !== "protos");
const currentProto = computed(() => (typeof route.params.name === "string" ? route.params.name : null));
const onProtos = computed(() => route.name === "protos" || currentProto.value !== null);

watch(
  () => route.fullPath,
  () => {
    if (isMobile.value) setOpenMobile(false);
  },
);
</script>

<template>
  <Sidebar collapsible="icon">
    <!-- The sidebar is dark in both themes: the logo takes its light colour. -->
    <SidebarHeader class="starfield [--logo:var(--sidebar-primary)]">
      <SidebarMenu>
        <SidebarMenuItem>
          <SidebarMenuButton size="lg" as-child class="hover:bg-transparent">
            <RouterLink :to="{ name: 'overview' }">
              <span class="flex size-8 shrink-0 items-center justify-center">
                <NebulaLogo class="size-8" />
              </span>
              <span class="grid leading-tight">
                <span class="text-base font-semibold tracking-tight text-sidebar-foreground">{{ t("app.nebula") }}</span>
                <span class="text-xs text-sidebar-muted">{{ t("app.name") }}</span>
              </span>
            </RouterLink>
          </SidebarMenuButton>
        </SidebarMenuItem>
      </SidebarMenu>
    </SidebarHeader>

    <SidebarContent>
      <SidebarGroup>
        <SidebarGroupLabel class="text-sidebar-muted">{{ t("nav.navigation") }}</SidebarGroupLabel>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton as-child :is-active="route.name === 'overview'" :tooltip="t(overview.label)">
              <RouterLink :to="{ name: 'overview' }">
                <component :is="overview.icon" />
                <span>{{ t(overview.label) }}</span>
              </RouterLink>
            </SidebarMenuButton>
          </SidebarMenuItem>

          <Collapsible as-child default-open class="group/collapsible">
            <SidebarMenuItem>
              <SidebarMenuButton as-child :tooltip="t('nav.protos')" :is-active="onProtos">
                <RouterLink :to="{ name: 'protos' }">
                  <component :is="ICONS.proto" />
                  <span>{{ t("nav.protos") }}</span>
                </RouterLink>
              </SidebarMenuButton>
              <CollapsibleTrigger as-child>
                <SidebarMenuAction class="data-[state=open]:rotate-90" :aria-label="t('nav.protos')">
                  <ChevronRight />
                </SidebarMenuAction>
              </CollapsibleTrigger>
              <CollapsibleContent>
                <!-- Over the whole width on the right: each dot under the chevron that folds the list. -->
                <SidebarMenuSub class="mr-0 pr-0">
                  <SidebarMenuSubItem v-if="protos.protos?.length === 0">
                    <span class="px-2 py-1 text-xs text-sidebar-muted">{{ t("nav.noProtos") }}</span>
                  </SidebarMenuSubItem>
                  <SidebarMenuSubItem v-for="proto in protos.protos ?? []" :key="proto.name">
                    <SidebarMenuSubButton as-child :is-active="currentProto === proto.name" class="pr-2.5">
                      <RouterLink :to="{ name: 'proto', params: { name: proto.name } }">
                        <span>{{ proto.name }}</span>
                        <LiveDot :state="proto.error ? 'unreadable' : proto.status" class="ml-auto" />
                        <span class="sr-only">{{ t(`status.${proto.error ? "unreadable" : proto.status}`) }}</span>
                      </RouterLink>
                    </SidebarMenuSubButton>
                  </SidebarMenuSubItem>
                </SidebarMenuSub>
              </CollapsibleContent>
            </SidebarMenuItem>
          </Collapsible>

          <SidebarMenuItem v-for="section in others" :key="section.route">
            <SidebarMenuButton as-child :is-active="route.name === section.route" :tooltip="t(section.label)">
              <RouterLink :to="{ name: section.route }">
                <component :is="section.icon" />
                <span>{{ t(section.label) }}</span>
              </RouterLink>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarGroup>
    </SidebarContent>
    <SidebarRail />
  </Sidebar>
</template>
