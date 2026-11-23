<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, type RouteLocationRaw, useRoute } from "vue-router";
import { pageContext } from "@/lib/page-context";

// Where the page is, at the head of the page on a computer, in mono capitals as the mockup writes it:
// Protos · shop · Pulsars · nightly, then what the page adds (usePageContext). Each level but the last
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
  const proto = { label: name ?? "", to: { name: "proto", params: { name } } };
  const tab = (label: string) => [protos, proto, { label }];
  switch (route.name) {
    case "protos":
      return [{ label: t("nav.protos") }];
    case "proto":
      return [protos, { label: name! }];
    case "proto-services":
      return tab(t("nav.services"));
    case "logs":
      return [protos, proto, { label: t("nav.services"), to: { name: "proto-services", params: { name } } }, { label: service! }];
    case "proto-previews":
      return tab(t("proto.tabs.previews"));
    case "proto-pulsars":
      return tab(t("nav.pulsars"));
    case "pulsar":
      return [protos, proto, { label: t("nav.pulsars"), to: { name: "proto-pulsars", params: { name } } }, { label: pulsar! }];
    case "proto-volumes":
      return tab(t("proto.tabs.volumes"));
    case "proto-sharing":
      return tab(t("proto.tabs.sharing"));
    case "proto-variables":
      return tab(t("proto.tabs.variables"));
    case "proto-charts":
      return tab(t("proto.tabs.charts"));
    case "proto-configurations-skills":
    case "proto-configurations-claude":
    case "proto-configurations-mcp":
      return [
        protos,
        proto,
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
    case "inbox":
    case "repositories":
    case "guests":
    case "volumes":
    case "clean":
    case "activity":
      return [{ label: t(`nav.${String(route.name)}`) }];
    case "account":
    case "account-github-return":
    case "account-github-installed":
      return [{ label: t("account.label") }];
    default:
      return [{ label: t("nav.overview") }];
  }
});
</script>

<template>
  <nav :aria-label="t('nav.breadcrumb')" class="min-w-0">
    <ol class="eq-label flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1">
      <li v-for="(crumb, index) in crumbs" :key="index" class="flex min-w-0 items-center gap-1.5">
        <span v-if="index > 0" aria-hidden="true">·</span>
        <RouterLink v-if="crumb.to && index < crumbs.length - 1" :to="crumb.to" class="truncate text-mute no-underline hover:text-ink">
          {{ crumb.label }}
        </RouterLink>
        <span v-else class="truncate" :aria-current="index === crumbs.length - 1 ? 'page' : undefined">{{ crumb.label }}</span>
      </li>
      <li v-if="pageContext" class="flex min-w-0 items-center gap-1.5">
        <span aria-hidden="true">·</span>
        <span class="truncate">{{ pageContext }}</span>
      </li>
    </ol>
  </nav>
</template>
