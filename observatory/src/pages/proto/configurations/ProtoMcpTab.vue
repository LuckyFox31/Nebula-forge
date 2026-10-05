<script setup lang="ts">
import type { Proto } from "../../../../shared/protos";
import McpPanel from "@/components/configurations/McpPanel.vue";

// The MCP servers of a Proto: its .mcp.json, never committed by Nebula.
defineProps<{ proto: Proto }>();
</script>

<template>
  <McpPanel :key="proto.name" :proto="proto.name" />
</template>
