<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { ChevronLeft, ChevronRight } from "@lucide/vue";
import { Button } from "@/components/ui/button";

// The pages of a long list: previous, where we are, next. Hidden while there is a single page.
defineProps<{ page: number; pages: number }>();
const emit = defineEmits<{ "update:page": [page: number] }>();
const { t } = useI18n();
</script>

<template>
  <nav v-if="pages > 1" class="flex items-center justify-between gap-2" :aria-label="t('common.pagination')">
    <Button variant="outline" size="sm" :disabled="page <= 1" :aria-label="t('common.previousPage')" @click="emit('update:page', page - 1)">
      <ChevronLeft />
      <span class="hidden sm:inline">{{ t("common.previousPage") }}</span>
    </Button>
    <p class="text-xs text-muted-foreground tabular-nums" aria-live="polite">{{ t("common.pageOf", { page, pages }) }}</p>
    <Button variant="outline" size="sm" :disabled="page >= pages" :aria-label="t('common.nextPage')" @click="emit('update:page', page + 1)">
      <span class="hidden sm:inline">{{ t("common.nextPage") }}</span>
      <ChevronRight />
    </Button>
  </nav>
</template>
