<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, type RouteLocationRaw, useRoute } from "vue-router";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";

// Where the page is, from its route: Protos › shop › Pulsars › nightly. Each level but the last
// leads back to it.
const { t } = useI18n();
const route = useRoute();

interface Crumb {
  label: string;
  to?: RouteLocationRaw;
}

const crumbs = computed<Crumb[]>(() => {
  const { name, service, pulsar, repository } = route.params as Record<string, string | undefined>;
  const protos = { label: t("nav.protos"), to: { name: "protos" } };
  const proto = name ? { label: name, to: { name: "proto", params: { name } } } : null;
  switch (route.name) {
    case "protos":
      return [{ label: t("nav.protos") }];
    case "proto":
      return [protos, { label: name! }];
    case "proto-services":
      return [protos, proto!, { label: t("nav.services") }];
    case "logs":
      return [protos, proto!, { label: t("nav.services"), to: { name: "proto-services", params: { name } } }, { label: service! }];
    case "proto-previews":
      return [protos, proto!, { label: t("proto.tabs.previews") }];
    case "proto-pulsars":
      return [protos, proto!, { label: t("nav.pulsars") }];
    case "pulsar":
      return [protos, proto!, { label: t("nav.pulsars"), to: { name: "proto-pulsars", params: { name } } }, { label: pulsar! }];
    case "proto-volumes":
      return [protos, proto!, { label: t("proto.tabs.volumes") }];
    case "proto-sharing":
      return [protos, proto!, { label: t("proto.tabs.sharing") }];
    case "proto-configurations-skills":
    case "proto-configurations-claude":
    case "proto-configurations-mcp":
      return [
        protos,
        proto!,
        { label: t("proto.tabs.configurations"), to: { name: "proto-configurations", params: { name } } },
        { label: t(`configurations.tabs.${String(route.name).split("-").pop()}`) },
      ];
    case "configurations-skills":
    case "configurations-claude":
    case "configurations-mcp":
      return [
        { label: t("nav.configurations"), to: { name: "configurations" } },
        { label: t(`configurations.tabs.${String(route.name).split("-").pop()}`) },
      ];
    case "repositories-review":
      return [{ label: t("nav.repositories"), to: { name: "repositories" } }, { label: repository! }];
    case "repositories":
    case "guests":
    case "volumes":
    case "clean":
    case "activity":
      return [{ label: t(`nav.${String(route.name)}`) }];
    default:
      return [{ label: t("nav.overview") }];
  }
});
</script>

<template>
  <Breadcrumb :aria-label="t('nav.breadcrumb')" class="min-w-0">
    <BreadcrumbList class="flex-nowrap">
      <template v-for="(crumb, index) in crumbs" :key="index">
        <BreadcrumbSeparator v-if="index > 0" />
        <BreadcrumbItem class="min-w-0" :class="{ 'hidden sm:inline-flex': index < crumbs.length - 1 }">
          <BreadcrumbPage v-if="index === crumbs.length - 1" class="truncate font-medium">{{ crumb.label }}</BreadcrumbPage>
          <BreadcrumbLink v-else-if="crumb.to" as-child>
            <RouterLink :to="crumb.to" class="truncate">{{ crumb.label }}</RouterLink>
          </BreadcrumbLink>
          <span v-else class="truncate">{{ crumb.label }}</span>
        </BreadcrumbItem>
      </template>
    </BreadcrumbList>
  </Breadcrumb>
</template>
