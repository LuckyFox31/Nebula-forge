<script setup lang="ts">
import { useI18n } from "vue-i18n";
import type { ProtoStatus } from "../../shared/protos";
import StateBadge from "@/components/StateBadge.vue";

defineProps<{ status: ProtoStatus }>();
const { t } = useI18n();
</script>

<template>
  <StateBadge :state="status" :label="t(`status.${status}`)" />
</template>
