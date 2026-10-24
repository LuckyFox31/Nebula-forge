<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { SectionHeader } from "@/components/equinox";
import InboxEmpty from "@/components/inbox/InboxEmpty.vue";
import InboxList from "@/components/inbox/InboxList.vue";
import { Skeleton } from "@/components/ui/skeleton";
import { useSkyStore } from "@/stores/sky";

// The Inbox on the overview, in place of the card of alerts before Equinox: its first items, the most
// serious first, and the way to the page Inbox for all of them. An empty Inbox says so in one line.
withDefaults(defineProps<{ index?: number }>(), { index: 1 });
const { t } = useI18n();
const sky = useSkyStore();

/** How many items the overview shows: the rest is on the page Inbox. */
const EXCERPT = 4;
const shown = computed(() => sky.inbox.slice(0, EXCERPT));
const count = computed(() => sky.inbox.length);
</script>

<template>
  <section aria-labelledby="inbox-excerpt" class="flex flex-col gap-4">
    <SectionHeader
      :index="index"
      id="inbox-excerpt"
      :title="t('inbox.title')"
      :count="count > 0 ? count : null"
      :count-label="t('inbox.count', { n: count }, count)"
    >
      <template #action>
        <RouterLink :to="{ name: 'inbox' }" class="text-sm">
          {{ count > EXCERPT ? t("inbox.seeAll", { n: count }) : t("inbox.open") }}
        </RouterLink>
      </template>
    </SectionHeader>
    <div v-if="!sky.ready && count === 0" class="grid gap-3">
      <Skeleton v-for="row in 2" :key="row" class="h-12 w-full" />
    </div>
    <InboxEmpty v-else-if="count === 0" compact />
    <InboxList v-else :items="shown" :now="sky.now" />
  </section>
</template>
