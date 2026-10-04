<script setup lang="ts">
import McpPanel from "@/components/configurations/McpPanel.vue";

// The global MCP servers: those every session reads, the Nursery and the Pulsars included. The plugins
// join them in this tab.
</script>

<template>
  <McpPanel :proto="null" />
</template>
