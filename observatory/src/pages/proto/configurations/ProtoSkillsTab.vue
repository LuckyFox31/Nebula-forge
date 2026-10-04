<script setup lang="ts">
import type { Proto } from "../../../../shared/protos";
import SkillsPanel from "@/components/configurations/SkillsPanel.vue";

// The Skills of a Proto: in its repository, never committed by Nebula.
defineProps<{ proto: Proto }>();
</script>

<template>
  <SkillsPanel :key="proto.name" :proto="proto.name" />
</template>
