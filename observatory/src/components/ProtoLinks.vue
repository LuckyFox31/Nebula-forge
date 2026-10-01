<script setup lang="ts">
import { Code, ExternalLink, GitBranch } from "@lucide/vue";
import type { Proto } from "../../shared/protos";
import { Button } from "@/components/ui/button";

defineProps<{ proto: Proto }>();

function hostOf(url: string) {
  return new URL(url).host;
}
</script>

<template>
  <div class="flex flex-wrap gap-2">
    <Button
      v-for="preview in proto.previews"
      :key="preview.url"
      as="a"
      :href="preview.url"
      target="_blank"
      rel="noopener noreferrer"
      size="sm"
    >
      <ExternalLink aria-hidden="true" />
      {{ hostOf(preview.url) }}
    </Button>
    <Button as="a" :href="proto.codeServerUrl" target="_blank" rel="noopener noreferrer" variant="outline" size="sm">
      <Code aria-hidden="true" />
      Code
    </Button>
    <Button
      v-if="proto.github"
      as="a"
      :href="proto.github"
      target="_blank"
      rel="noopener noreferrer"
      variant="outline"
      size="sm"
    >
      <GitBranch aria-hidden="true" />
      GitHub
    </Button>
  </div>
</template>
