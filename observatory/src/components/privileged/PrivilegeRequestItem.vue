<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { ShieldQuestion } from "@lucide/vue";
import type { PrivilegeRequest } from "../../../shared/protos";
import AlertItem from "@/components/AlertItem.vue";
import { Badge } from "@/components/ui/badge";
import { formatMoment, formatRelative } from "@/lib/format";

// A request to make a Proto a Privileged Proto (ADR 0030), as the owner reads it: the reason in the words of who
// asked, where it comes from and when. The same on the overview and on the page of the Proto.
defineProps<{ request: PrivilegeRequest; title: string; now?: number }>();
const { t } = useI18n();
</script>

<template>
  <AlertItem :icon="ShieldQuestion" tone="primary">
    <template #title>{{ title }}</template>
    <blockquote class="border-l-2 pl-3 text-sm wrap-anywhere">{{ request.reason }}</blockquote>
    <template #meta>
      <Badge variant="secondary" class="font-normal">{{ t(`activity.origins.${request.origin}`) }}</Badge>
      <time :datetime="request.at" :title="formatMoment(request.at)">{{ formatRelative(Date.parse(request.at), now) }}</time>
    </template>
    <template v-if="$slots.action" #action><slot name="action" /></template>
    <template v-if="$slots.default" #footer><slot /></template>
  </AlertItem>
</template>
