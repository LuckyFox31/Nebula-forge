<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { ChevronRight } from "@lucide/vue";
import { NEAR_MEMORY_LIMIT, type Proto } from "../../../shared/protos";
import { CellGauge, SectionHeader } from "@/components/equinox";
import NewProtoDialog from "@/components/overview/NewProtoDialog.vue";
import ProtoAvatar from "@/components/overview/ProtoAvatar.vue";
import { Skeleton } from "@/components/ui/skeleton";
import { formatBytes } from "@/lib/format";

// The Protos on the overview, as the mockup lays them out: on a computer a table of their state, their
// services, their session, their memory against their ceiling and their first Preview, each row leading to
// the page of its Proto; on a phone the first three as rows, then one row for the others. The full list,
// with its actions, is the page Protos.
const props = withDefaults(defineProps<{ protos: Proto[] | null; error?: string; index?: number }>(), { error: "", index: 2 });
const { t } = useI18n();

/** How many Protos the table of a computer shows, and the rows of a phone before "the others". */
const SHOWN = 8;
const PHONE_SHOWN = 3;

const list = computed(() => props.protos ?? []);
const running = computed(() => list.value.filter((proto) => proto.status !== "stopped").length);
const rest = computed(() => list.value.slice(PHONE_SHOWN));

function servicesUp(proto: Proto) {
  return proto.services.filter((service) => service.state === "running").length;
}

/** The services that stopped or are unhealthy, while the Proto runs: what the row of a phone tells. */
function broken(proto: Proto) {
  if (proto.status === "stopped") return [];
  return proto.services.filter((service) => ["exited", "dead", "restarting"].includes(service.state) || service.health === "unhealthy");
}

function near(proto: Proto) {
  const memory = proto.memory;
  return !!memory?.limit && memory.used !== null && memory.used >= memory.limit * NEAR_MEMORY_LIMIT;
}

/** The host of the first Preview, as the table writes it. */
function previewHost(proto: Proto) {
  const url = proto.previews[0]?.url;
  if (!url) return null;
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

/** The line under the name of a Proto on a phone: its services, then its session or what broke. */
function phoneLine(proto: Proto) {
  if (proto.error) return t("protoRow.unreadable");
  const services = t("overview.protos.services", { running: servicesUp(proto), n: proto.services.length }, proto.services.length);
  const down = broken(proto);
  if (down.length > 0) {
    const first = down[0]!;
    return `${services} · ${t(first.health === "unhealthy" ? "overview.protos.unhealthy" : "overview.protos.down", { service: first.name })}`;
  }
  return `${services} · ${proto.session === "active" ? t("overview.protos.sessionLive") : t("overview.protos.sessionIdle")}`;
}

const DOT: Record<string, string> = { running: "bg-ok", partial: "bg-warn" };
</script>

<template>
  <section aria-labelledby="overview-protos" class="flex flex-col gap-3 md:gap-4">
    <SectionHeader :index="props.index" id="overview-protos" :title="t('nav.protos')">
      <template v-if="props.protos && list.length > 0" #meta>
        <span class="hidden md:inline">{{ t("overview.protos.running", { running, total: list.length }) }}</span>
        <span class="md:hidden">{{ running }} / {{ list.length }}</span>
      </template>
      <template #action>
        <RouterLink :to="{ name: 'protos' }" class="inline-flex min-h-11 items-center text-sm md:min-h-0">
          <span class="hidden md:inline">{{ t("overview.protos.all") }} →</span>
          <span class="md:hidden">{{ t("overview.protos.allShort") }}</span>
        </RouterLink>
      </template>
    </SectionHeader>

    <p v-if="props.error" class="text-sm text-bad" role="alert">{{ props.error }}</p>
    <div v-else-if="props.protos === null" class="grid gap-3">
      <Skeleton v-for="row in 3" :key="row" class="h-12 w-full" />
    </div>
    <div v-else-if="list.length === 0" class="flex flex-wrap items-center gap-3 border-y border-line py-4">
      <p class="m-0 min-w-0 flex-1 text-[15px] text-mute">{{ t("empty.description") }}</p>
      <NewProtoDialog variant="outline" />
    </div>

    <template v-else>
      <!-- A computer: the table, scrolled in its frame when the window is narrow. -->
      <div class="hidden overflow-x-auto md:block">
        <div class="min-w-[880px] xl:min-w-0">
          <div
            class="grid grid-cols-[minmax(0,1.3fr)_110px_90px_90px_minmax(0,1fr)_minmax(0,1.3fr)] items-center gap-[18px] pb-2.5"
            aria-hidden="true"
          >
            <span class="eq-label">{{ t("overview.protos.name") }}</span>
            <span class="eq-label">{{ t("overview.protos.state") }}</span>
            <span class="eq-label">{{ t("overview.protos.servicesLabel") }}</span>
            <span class="eq-label">{{ t("overview.protos.session") }}</span>
            <span class="eq-label">{{ t("overview.protos.memory") }}</span>
            <span class="eq-label">{{ t("overview.protos.preview") }}</span>
          </div>
          <ul role="list" class="m-0 list-none border-b border-line p-0">
            <li
              v-for="proto in list.slice(0, SHOWN)"
              :key="proto.name"
              class="relative grid grid-cols-[minmax(0,1.3fr)_110px_90px_90px_minmax(0,1fr)_minmax(0,1.3fr)] items-center gap-[18px] border-t border-line py-3.5 hover:bg-raise/60"
            >
              <span class="flex min-w-0 items-center gap-3">
                <ProtoAvatar :name="proto.name" :stopped="proto.status === 'stopped'" class="size-8 rounded-md text-sm" />
                <RouterLink
                  :to="{ name: 'proto', params: { name: proto.name } }"
                  class="truncate font-display text-[17px] leading-none font-semibold no-underline after:absolute after:inset-0 hover:underline"
                  :class="proto.status === 'stopped' ? 'text-mute' : 'text-ink'"
                  :title="proto.name"
                >
                  {{ proto.name }}
                </RouterLink>
                <span v-if="proto.privileged_request" class="eq-label rounded-sm px-1.5 py-[3px] text-highlight shadow-[inset_0_0_0_1px_var(--highlight)]">
                  {{ t("overview.protos.request") }}
                </span>
              </span>
              <span class="inline-flex items-center gap-2 text-sm" :class="proto.status === 'stopped' ? 'text-mute' : ''">
                <span
                  class="size-2 rounded-full"
                  :class="proto.error ? 'bg-bad' : (DOT[proto.status] ?? 'shadow-[inset_0_0_0_1.5px_var(--mute)]')"
                  aria-hidden="true"
                />
                {{ proto.error ? t("status.unreadable") : t(`status.${proto.status}`) }}
              </span>
              <span class="eq-mono tabular-nums" :class="proto.status === 'partial' ? 'text-warn' : proto.status === 'stopped' ? 'text-mute' : ''">
                <span class="sr-only">{{ t("overview.protos.servicesLabel") }}:</span>
                {{ servicesUp(proto) }} / {{ proto.services.length }}
              </span>
              <span class="text-sm" :class="proto.session === 'active' ? '' : 'text-mute'">
                {{ proto.session === "active" ? t("overview.protos.live") : t("overview.protos.idle") }}
              </span>
              <span class="flex min-w-0 items-center gap-2.5">
                <template v-if="proto.memory?.limit && proto.memory.used !== null">
                  <CellGauge
                    :value="proto.memory.used"
                    :max="proto.memory.limit"
                    :label="t('overview.protos.memoryOf', { used: formatBytes(proto.memory.used), limit: formatBytes(proto.memory.limit) })"
                  />
                  <span class="font-mono text-[11px] leading-none font-medium" :class="near(proto) ? 'text-warn' : 'text-faint'">
                    {{ formatBytes(proto.memory.used) }}
                  </span>
                </template>
                <CellGauge v-else :value="0" :max="1" decorative />
              </span>
              <span class="min-w-0 truncate">
                <a
                  v-if="previewHost(proto)"
                  :href="proto.previews[0]!.url"
                  target="_blank"
                  rel="noopener"
                  class="relative z-10 eq-mono text-link"
                  :aria-label="t('overview.protos.openPreview', { host: previewHost(proto) })"
                >
                  {{ previewHost(proto) }} ↗
                </a>
                <span v-else class="eq-mono text-faint">—</span>
              </span>
            </li>
          </ul>
        </div>
      </div>

      <!-- A phone: the first Protos as rows, then one row for the others. -->
      <div class="flex flex-col md:hidden">
        <RouterLink
          v-for="(proto, row) in list.slice(0, PHONE_SHOWN)"
          :key="proto.name"
          :to="{ name: 'proto', params: { name: proto.name } }"
          class="flex min-h-16 items-center gap-3 border-t border-line text-ink no-underline"
          :class="row === list.length - 1 ? 'border-b' : ''"
        >
          <ProtoAvatar :name="proto.name" :stopped="proto.status === 'stopped'" class="size-10 rounded-lg text-[15px]" />
          <span class="min-w-0 flex-1">
            <span class="block truncate font-display text-base leading-tight font-semibold">{{ proto.name }}</span>
            <span class="block truncate text-[13px]" :class="broken(proto).length > 0 || proto.error ? 'text-warn' : 'text-mute'">{{ phoneLine(proto) }}</span>
          </span>
          <span
            class="size-2.5 rounded-full"
            :class="proto.error ? 'bg-bad' : (DOT[proto.status] ?? 'shadow-[inset_0_0_0_1.5px_var(--mute)]')"
            role="img"
            :aria-label="proto.error ? t('status.unreadable') : t(`status.${proto.status}`)"
          />
        </RouterLink>
        <RouterLink
          v-if="rest.length > 0"
          :to="{ name: 'protos' }"
          class="flex min-h-16 items-center gap-3 border-y border-line text-ink no-underline"
        >
          <span class="grid size-10 shrink-0 place-items-center rounded-lg bg-raise-2 font-display text-[15px] font-semibold text-mute" aria-hidden="true">
            +{{ rest.length }}
          </span>
          <span class="min-w-0 flex-1">
            <span class="block truncate font-display text-base leading-tight font-semibold">{{ rest.map((proto) => proto.name).join(", ") }}</span>
            <span class="block truncate text-[13px] text-mute">
              {{
                t("overview.protos.restLine", {
                  running: rest.filter((proto) => proto.status !== "stopped").length,
                  stopped: rest.filter((proto) => proto.status === "stopped").length,
                })
              }}
            </span>
          </span>
          <ChevronRight class="size-4 text-faint" aria-hidden="true" />
        </RouterLink>
      </div>
    </template>
  </section>
</template>
