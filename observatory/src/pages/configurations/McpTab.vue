<script setup lang="ts">
import McpPanel from "@/components/configurations/McpPanel.vue";
import PluginsPanel from "@/components/configurations/PluginsPanel.vue";

// The global MCP servers and plugins: those every session reads, the Nursery and the Pulsars included.
</script>

<template>
  <div class="grid gap-8">
    <McpPanel :proto="null" />
    <PluginsPanel :proto="null" />
  </div>
</template>
