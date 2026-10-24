<script setup lang="ts">
import type { Proto } from "../../../../shared/protos";
import McpPanel from "@/components/configurations/McpPanel.vue";
import PluginsPanel from "@/components/configurations/PluginsPanel.vue";

// The MCP servers and plugins of a Proto: its .mcp.json and its .claude/settings.json, never committed by Nebula.
defineProps<{ proto: Proto }>();
</script>

<template>
  <div class="flex flex-col gap-10">
    <McpPanel :key="proto.name" :proto="proto.name" />
    <PluginsPanel :key="`plugins-${proto.name}`" :proto="proto.name" />
  </div>
</template>
