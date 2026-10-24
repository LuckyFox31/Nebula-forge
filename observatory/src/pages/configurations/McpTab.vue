<script setup lang="ts">
import McpPanel from "@/components/configurations/McpPanel.vue";
import PluginsPanel from "@/components/configurations/PluginsPanel.vue";

// The global MCP servers and plugins: those every session reads, the Nursery and the Pulsars included.
</script>

<template>
  <div class="flex flex-col gap-10">
    <McpPanel :proto="null" />
    <PluginsPanel :proto="null" />
  </div>
</template>
