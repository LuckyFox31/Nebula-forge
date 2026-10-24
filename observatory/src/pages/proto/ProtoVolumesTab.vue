<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import type { Volume } from "../../../shared/docker";
import type { Proto } from "../../../shared/protos";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import VolumesTable from "@/components/volumes/VolumesTable.vue";
import { api, errorMessage } from "@/lib/api";
import { useProtoCountsStore } from "@/stores/proto-counts";

// The volumes of a Proto: those of its compose project, read through the route of all the volumes.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const counts = useProtoCountsStore();
const volumes = ref<Volume[] | null>(null);
const error = ref("");
const mine = computed(() => volumes.value?.filter((volume) => volume.proto === props.proto.name) ?? null);

async function load() {
  try {
    volumes.value = (await api<{ volumes: Volume[] }>("/volumes")).volumes;
    // The count beside the tab follows the list.
    counts.noteVolumes(volumes.value);
    error.value = "";
  } catch (caught) {
    error.value = errorMessage(caught);
  }
}

onMounted(load);
watch(() => props.proto.name, load);
</script>

<template>
  <Card class="gap-2 py-4 card-elevated">
    <CardHeader>
      <CardTitle>{{ t("volumes.title") }}</CardTitle>
      <CardDescription>{{ t("volumes.description") }}</CardDescription>
    </CardHeader>
    <CardContent class="px-2">
      <p v-if="error" class="px-4 text-sm text-destructive" role="alert">{{ error }}</p>
      <div v-else-if="mine === null" class="grid gap-2 px-4"><Skeleton v-for="index in 3" :key="index" class="h-9 w-full" /></div>
      <p v-else-if="mine.length === 0" class="py-6 text-center text-sm text-muted-foreground">{{ t("volumes.empty") }}</p>
      <VolumesTable v-else :volumes="mine" hide-proto @changed="load" />
    </CardContent>
  </Card>
</template>
