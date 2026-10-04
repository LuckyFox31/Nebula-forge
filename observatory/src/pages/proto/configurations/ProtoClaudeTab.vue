<script setup lang="ts">
import type { Proto } from "../../../../shared/protos";
import ClaudePanel from "@/components/configurations/ClaudePanel.vue";

// The configuration of Claude of a Proto: in its repository, never committed by Nebula.
defineProps<{ proto: Proto }>();
</script>

<template>
  <ClaudePanel :key="proto.name" :proto="proto.name" />
</template>
