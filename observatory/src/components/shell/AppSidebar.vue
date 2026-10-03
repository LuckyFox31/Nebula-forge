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

const [overview, ...others] = SECTIONS;
const currentProto = computed(() => (typeof route.params.name === "string" ? route.params.name : null));

watch(
  () => route.fullPath,
  () => {
    if (isMobile.value) setOpenMobile(false);
  },
);
</script>

<template>
  <Sidebar collapsible="icon">
    <SidebarHeader class="starfield">
      <SidebarMenu>
        <SidebarMenuItem>
          <SidebarMenuButton size="lg" as-child class="hover:bg-transparent">
            <RouterLink :to="{ name: 'overview' }">
              <span class="flex size-8 shrink-0 items-center justify-center">
                <NebulaLogo class="size-8" />
              </span>
              <span class="grid leading-tight">
                <span class="nebula-text text-base font-semibold tracking-tight">{{ t("app.nebula") }}</span>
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
            <SidebarMenuButton as-child :is-active="route.name === 'overview'" :tooltip="t(overview!.label)">
              <RouterLink :to="{ name: 'overview' }">
                <component :is="overview!.icon" />
                <span>{{ t(overview!.label) }}</span>
              </RouterLink>
            </SidebarMenuButton>
          </SidebarMenuItem>

          <Collapsible as-child default-open class="group/collapsible">
            <SidebarMenuItem>
              <CollapsibleTrigger as-child>
                <SidebarMenuButton :tooltip="t('nav.protos')" :is-active="currentProto !== null">
                  <component :is="ICONS.proto" />
                  <span>{{ t("nav.protos") }}</span>
                  <ChevronRight class="ml-auto transition-transform group-data-[state=open]/collapsible:rotate-90" />
                </SidebarMenuButton>
              </CollapsibleTrigger>
              <CollapsibleContent>
                <SidebarMenuSub>
                  <SidebarMenuSubItem v-if="protos.protos?.length === 0">
                    <span class="px-2 py-1 text-xs text-sidebar-muted">{{ t("nav.noProtos") }}</span>
                  </SidebarMenuSubItem>
                  <SidebarMenuSubItem v-for="proto in protos.protos ?? []" :key="proto.name">
                    <SidebarMenuSubButton as-child :is-active="currentProto === proto.name">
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
