<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { usePreferredReducedMotion } from "@vueuse/core";
import { RefreshCw, ShieldCheck } from "@lucide/vue";
import { DOCKER_DISK, type ActivityEntry } from "../../shared/activity";
import type { CleanView } from "../../shared/docker";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { MonoLabel, SectionHeader } from "@/components/equinox";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { currentLocale } from "@/i18n";
import { api, errorMessage } from "@/lib/api";
import { daysAgo, DISK_CELLS, diskCells, FREED_CELLS, splitCells } from "@/lib/clean";
import { formatBytes, formatClock, formatPercent, formatShare } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";

// The page Clean up (spec #195, mockup Clean*): what a clean of Docker frees, by kind, on a bar of a
// hundred cells; the disk of the server now and after the clean; what a clean never touches; then the
// last cleans with the bytes each freed (Activity keeps them). The clean asks for a confirmation, sweeps
// the bar while it runs, then the page says what it freed. It never touches a volume.
const { t } = useI18n();
const actions = useActionsStore();
const reducedMotion = usePreferredReducedMotion();
const view = ref<CleanView | null>(null);
const loading = ref(false);
const error = ref("");
const confirming = ref(false);
/** The estimate the confirmation was opened on: its text stays while it closes, though the page reads the estimate again. */
const asked = ref<CleanView["estimate"] | null>(null);
/** The bytes the clean asked from this page freed, once it succeeded; null before. */
const justFreed = ref<number | null>(null);
/** The cells of the bar swept while the clean runs, from the left. */
const swept = ref(0);
let sweeper: ReturnType<typeof setInterval> | null = null;
const busy = computed(() => actions.running(DOCKER_DISK));

const estimate = computed(() => view.value?.estimate ?? null);
const total = computed(() => estimate.value?.total ?? 0);
const freeSize = computed(() => formatBytes(total.value));

/** The three kinds a clean removes, in the order of the mockup, with the level of the sky each one takes. */
const kinds = computed(() => {
  const value = estimate.value;
  if (!value) return [];
  const list = [
    { key: "images", label: t("clean.images"), bytes: value.images.bytes, count: t("clean.imagesCount", { n: value.images.count }, value.images.count), cell: "bg-sky-4" },
    { key: "cache", label: t("clean.buildCache"), bytes: value.build_cache.bytes, count: t("clean.entriesCount", { n: value.build_cache.count }, value.build_cache.count), cell: "bg-sky-3" },
    { key: "containers", label: t("clean.containers"), bytes: value.containers.bytes, count: t("clean.containersCount", { n: value.containers.count }, value.containers.count), cell: "bg-sky-2" },
  ];
  const cells = splitCells(list.map((kind) => kind.bytes), FREED_CELLS);
  return list.map((kind, index) => ({ ...kind, cells: cells[index]!, share: value.total > 0 ? kind.bytes / value.total : 0 }));
});

/** The hundred cells of the bar: each the colour of its kind, empty once swept or when nothing is left. */
const bar = computed(() => {
  const cells = kinds.value.flatMap((kind) => Array<string>(kind.cells).fill(kind.cell));
  while (cells.length < FREED_CELLS) cells.push("bg-sky-empty");
  return cells.map((cell, index) => (index < swept.value ? "bg-sky-empty" : cell));
});

const barLabel = computed(() => {
  if (total.value === 0) return t("clean.barEmpty");
  const [images, cache, containers] = kinds.value.map((kind) => formatPercent(kind.share));
  return t("clean.barLabel", { images, cache, containers });
});

/** The disk now, and after the clean while there is something to free. */
const disk = computed(() => {
  const used = view.value?.disk;
  if (!used || used.total <= 0) return null;
  const after = Math.max(0, used.used - total.value);
  const now = diskCells(used.used, used.total, total.value);
  const later = diskCells(after, used.total, 0);
  return {
    now: t("clean.diskOf", { used: formatBytes(used.used), total: formatBytes(used.total), share: formatShare(used.used, used.total) }),
    after: t("clean.diskOf", { used: formatBytes(after), total: formatBytes(used.total), share: formatShare(after, used.total) }),
    nowCells: Array.from({ length: DISK_CELLS }, (_, index) =>
      index >= now.used ? "bg-sky-empty" : index >= now.used - now.freeable ? "bg-highlight" : "bg-sky-3",
    ),
    afterCells: Array.from({ length: DISK_CELLS }, (_, index) => (index < later.used ? "bg-sky-3" : "bg-sky-empty")),
  };
});

/** The head of the page: what there is to free, or that Docker is clean, and what the clean just freed. */
const headline = computed(() => {
  if (total.value > 0) return { lead: "", main: t("clean.toFree", { size: freeSize.value }), tone: "text-highlight" };
  const main = justFreed.value !== null ? t("clean.freed", { size: formatBytes(justFreed.value) }) : t("clean.nothingToFree");
  return { lead: `${t("clean.isClean")} `, main, tone: "text-ok" };
});

const cleanLabel = computed(() =>
  busy.value ? t("clean.cleaning") : total.value > 0 ? t("clean.action", { size: freeSize.value }) : t("clean.nothingAction"),
);

const confirmDescription = computed(() => {
  const value = asked.value;
  if (!value) return "";
  return t("clean.confirmDescription", {
    images: t("clean.unusedImages", { n: value.images.count }, value.images.count),
    containers: t("clean.stoppedContainers", { n: value.containers.count }, value.containers.count),
  });
});

/** When a clean ran: "Today 21:43", "Yesterday 21:10", "12 Oct 09:02", in the time of the Device. */
function when(at: number): string {
  const time = formatClock(at);
  const days = daysAgo(at, Date.now());
  if (days === 0) return t("clean.today", { time });
  if (days === 1) return t("clean.yesterday", { time });
  return `${new Date(at).toLocaleDateString(currentLocale(), { day: "numeric", month: "short" })} ${time}`;
}

function cleanLine(entry: ActivityEntry): string {
  return entry.freed === undefined ? t("clean.cleaned") : t("clean.cleanedFreed", { size: formatBytes(entry.freed) });
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    view.value = await api<CleanView>("/docker/clean");
    swept.value = 0;
  } catch (caught) {
    error.value = errorMessage(caught);
  }
  loading.value = false;
}

function ask() {
  asked.value = estimate.value;
  confirming.value = true;
}

async function clean() {
  const before = total.value;
  const succeeded = await actions.runOnDisk("docker-clean");
  if (succeeded) confirming.value = false;
  // What is left to free: nothing, or what a stopped container still held; and the clean in the last cleans.
  await load();
  if (succeeded) justFreed.value = view.value?.cleans[0]?.freed ?? before;
}

/**
 * While the clean runs, the bar empties from the left, short of its end until Docker answers; it stays swept until
 * the estimate is read again (load), so that what was freed never shows back for a moment.
 */
watch(busy, (running) => {
  if (sweeper !== null) clearInterval(sweeper);
  sweeper = null;
  if (!running || reducedMotion.value === "reduce") return;
  swept.value = 0;
  sweeper = setInterval(() => {
    if (swept.value < FREED_CELLS - 10) swept.value += 2;
  }, 60);
});

onMounted(load);
onBeforeUnmount(() => {
  if (sweeper !== null) clearInterval(sweeper);
});
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1600px] flex-col gap-7 pb-16 md:gap-10">
    <header class="flex flex-wrap items-end gap-5">
      <div class="flex max-w-[760px] flex-col gap-3">
        <MonoLabel>{{ t("clean.eyebrow") }}</MonoLabel>
        <h1 class="m-0 font-display text-[40px] leading-none font-semibold tracking-[-0.035em] md:text-[56px]">
          <template v-if="estimate">{{ headline.lead }}<span :class="headline.tone">{{ headline.main }}</span></template>
          <template v-else>{{ t("nav.clean") }}</template>
        </h1>
        <p class="m-0 text-[15px] leading-normal text-mute">{{ total > 0 || !estimate ? t("clean.leadReady") : t("clean.leadDone") }}</p>
      </div>
      <div class="flex flex-wrap gap-2.5 md:ml-auto">
        <Button variant="outline" :disabled="loading || busy" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" aria-hidden="true" />
          {{ t("common.refresh") }}
        </Button>
        <Button class="h-12 px-[22px] text-[15px]" :disabled="!estimate || busy || loading || total === 0" @click="ask">
          <component :is="ICONS.clean" aria-hidden="true" />
          {{ cleanLabel }}
        </Button>
      </div>
    </header>
    <p v-if="error" class="text-sm text-bad" role="alert">{{ error }}</p>

    <div v-if="view === null && !error" class="flex flex-col gap-4">
      <Skeleton class="h-14" />
      <Skeleton class="h-28" />
      <Skeleton class="h-20" />
    </div>
    <template v-else-if="view && estimate">
      <section class="flex flex-col gap-4" aria-labelledby="clean-frees">
        <SectionHeader id="clean-frees" :index="1" :title="t('clean.freesTitle')">
          <template #action><MonoLabel class="hidden md:inline">{{ t("clean.asDocker") }}</MonoLabel></template>
        </SectionHeader>
        <div class="grid grid-cols-[repeat(25,minmax(0,1fr))] gap-[3px] md:grid-cols-[repeat(50,minmax(0,1fr))]" role="img" :aria-label="barLabel">
          <span v-for="(cell, index) in bar" :key="index" class="h-[22px] transition-colors duration-500 motion-reduce:transition-none" :class="cell" />
        </div>
        <div class="grid border-y border-line md:grid-cols-3">
          <div
            v-for="kind in kinds"
            :key="kind.key"
            class="flex flex-col gap-2.5 border-t border-line py-[18px] first:border-t-0 md:border-t-0 md:border-l md:px-5 md:first:border-l-0 md:first:pl-0"
          >
            <span class="flex items-center gap-2">
              <span class="size-2.5" :class="kind.cell" aria-hidden="true" />
              <MonoLabel>{{ kind.label }}</MonoLabel>
            </span>
            <span class="font-display text-4xl leading-none font-semibold tracking-[-0.03em] tabular-nums" :class="total > 0 ? 'text-ink' : 'text-faint'">
              {{ formatBytes(kind.bytes) }}
            </span>
            <span class="text-[13px] text-faint">
              {{ total > 0 ? t("clean.note", { count: kind.count, share: formatPercent(kind.share) }) : t("clean.nothingLeft") }}
            </span>
          </div>
        </div>
        <p class="m-0 text-[13px] text-faint">{{ t("clean.stays") }}</p>
      </section>

      <section class="flex flex-col gap-4" aria-labelledby="clean-disk">
        <SectionHeader id="clean-disk" :index="2" :title="t('clean.diskTitle')" />
        <div v-if="disk" class="flex flex-col gap-2.5">
          <div class="flex flex-wrap items-baseline gap-2.5">
            <MonoLabel class="w-[110px]">{{ t("clean.now") }}</MonoLabel>
            <span class="eq-mono">{{ disk.now }}</span>
          </div>
          <div class="grid grid-cols-[repeat(30,minmax(0,1fr))] gap-0.5 md:grid-cols-[repeat(60,minmax(0,1fr))]" aria-hidden="true">
            <span v-for="(cell, index) in disk.nowCells" :key="index" class="h-3.5 transition-colors duration-500 motion-reduce:transition-none" :class="cell" />
          </div>
          <template v-if="total > 0">
            <div class="mt-2 flex flex-wrap items-baseline gap-2.5">
              <MonoLabel class="w-[110px]">{{ t("clean.after") }}</MonoLabel>
              <span class="eq-mono">{{ disk.after }}</span>
              <span class="text-[13px] text-ok">{{ t("clean.less", { size: freeSize }) }}</span>
            </div>
            <div class="grid grid-cols-[repeat(30,minmax(0,1fr))] gap-0.5 md:grid-cols-[repeat(60,minmax(0,1fr))]" aria-hidden="true">
              <span v-for="(cell, index) in disk.afterCells" :key="index" class="h-3.5" :class="cell" />
            </div>
          </template>
        </div>
        <p v-else class="m-0 text-sm text-mute">{{ t("clean.diskUnknown") }}</p>
      </section>

      <div class="grid grid-cols-[repeat(auto-fit,minmax(min(300px,100%),1fr))] gap-7">
        <section class="flex flex-col gap-3 rounded-[18px] bg-ok/8 p-5 shadow-[inset_0_0_0_1px_var(--ok)]" aria-labelledby="clean-never">
          <div class="flex items-center gap-2.5">
            <ShieldCheck class="size-[18px] text-ok" aria-hidden="true" />
            <h2 id="clean-never" class="m-0 font-display text-lg leading-none font-semibold">{{ t("clean.neverTitle") }}</h2>
          </div>
          <p class="m-0 text-sm leading-normal">{{ t("clean.neverBody") }}</p>
          <p class="m-0 text-[13px] leading-normal text-mute">{{ t("clean.neverNote") }}</p>
        </section>
        <section class="flex flex-col gap-1" aria-labelledby="clean-last">
          <div class="pb-2">
            <SectionHeader id="clean-last" :index="3" :title="t('clean.lastTitle')">
              <template #action>
                <RouterLink :to="{ name: 'activity' }" class="text-sm text-link underline-offset-4 hover:underline">
                  {{ t("nav.activity") }} <span aria-hidden="true">→</span>
                </RouterLink>
              </template>
            </SectionHeader>
          </div>
          <ul v-if="view.cleans.length" class="m-0 flex list-none flex-col p-0">
            <li v-for="entry in view.cleans" :key="entry.id" class="flex min-h-[52px] flex-wrap items-center gap-x-4 gap-y-1 border-t border-line py-2">
              <time class="eq-mono min-w-[130px] whitespace-nowrap text-faint" :datetime="new Date(entry.at).toISOString()">{{ when(entry.at) }}</time>
              <span class="text-sm">{{ cleanLine(entry) }}</span>
            </li>
          </ul>
          <p v-else class="m-0 flex min-h-[52px] items-center border-t border-line text-sm text-mute">{{ t("clean.noCleans") }}</p>
        </section>
      </div>
    </template>

    <ConfirmDialog
      v-if="estimate"
      v-model:open="confirming"
      :title="t('clean.confirmTitle')"
      :description="confirmDescription"
      :confirm="t('clean.action', { size: formatBytes(asked?.total ?? total) })"
      :busy="busy"
      @confirm="clean"
    />
  </div>
</template>
