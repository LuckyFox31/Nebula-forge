<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { NURSERY } from "../../../shared/activity";
import SessionControl from "@/components/SessionControl.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ICONS } from "@/lib/icons";
import { useProtosStore } from "@/stores/protos";

const { t } = useI18n();
const protos = useProtosStore();
</script>

<template>
  <Card class="gap-3 card-elevated">
    <CardHeader>
      <CardTitle class="flex items-center gap-2">
        <component :is="ICONS.nursery" class="size-4 text-muted-foreground" aria-hidden="true" />
        {{ t("nursery.title") }}
      </CardTitle>
      <CardDescription>{{ t("nursery.description") }}</CardDescription>
    </CardHeader>
    <CardContent>
      <SessionControl v-if="protos.nursery" :name="NURSERY" :session="protos.nursery.session" />
      <Skeleton v-else class="h-8 w-48" />
    </CardContent>
  </Card>
</template>
