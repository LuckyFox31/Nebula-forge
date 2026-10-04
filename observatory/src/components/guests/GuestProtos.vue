<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { badgeVariants } from "@/components/ui/badge";

// The Protos of a Guest, each leading to its tab Sharing.
defineProps<{ protos: string[] }>();
const { t } = useI18n();
</script>

<template>
  <span v-if="protos.length === 0" class="text-muted-foreground">{{ t("guests.noProtoLeft") }}</span>
  <RouterLink v-for="name in protos" :key="name" :to="{ name: 'proto-sharing', params: { name } }" :class="badgeVariants({ variant: 'secondary' })">
    {{ name }}
  </RouterLink>
</template>
