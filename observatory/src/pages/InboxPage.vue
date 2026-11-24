<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import InboxEmpty from "@/components/inbox/InboxEmpty.vue";
import InboxList from "@/components/inbox/InboxList.vue";
import { Skeleton } from "@/components/ui/skeleton";
import { useGithubStore } from "@/stores/github";
import { useSkyStore } from "@/stores/sky";

// The Inbox (CONTEXT.md): everything that waits on a decision or an action of the owner, the most
// serious first, each with the action that answers it. Nothing is postponed nor kept: an item leaves as
// soon as its cause does. The same list as the count of the sidebar, the badge of the tab of the phone
// and the excerpt on the overview (stores/sky.ts).
const { t } = useI18n();
const sky = useSkyStore();
const github = useGithubStore();
const count = computed(() => sky.inbox.length);
</script>

<template>
  <div class="flex w-full flex-col gap-6">
    <header class="flex flex-col gap-2">
      <h1 class="m-0 font-display text-[34px] leading-tight font-semibold md:text-[44px]">
        {{ sky.ready || count > 0 ? t("inbox.headline", { n: count }, count) : t("inbox.title") }}
      </h1>
      <p class="max-w-2xl text-[15px] text-mute">{{ t("inbox.description") }}</p>
    </header>

    <p v-if="sky.pulsarsError" class="text-sm text-bad" role="alert">{{ t("inbox.pulsarsError", { error: sky.pulsarsError }) }}</p>

    <p v-if="github.error" class="m-0 text-sm wrap-anywhere text-bad" role="alert">{{ t("inbox.githubError", { error: github.error }) }}</p>

    <div v-if="!sky.ready && count === 0" class="grid gap-3" :aria-label="t('inbox.loading')" role="status">
      <Skeleton v-for="row in 3" :key="row" class="h-14 w-full" />
    </div>
    <InboxEmpty v-else-if="count === 0" />
    <InboxList v-else :items="sky.inbox" :now="sky.now" />
  </div>
</template>
