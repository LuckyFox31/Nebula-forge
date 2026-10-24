<script setup lang="ts">
import { useI18n } from "vue-i18n";
import type { PlanMcpServer } from "../../../shared/repositories";
import ReviewSection from "@/components/repositories/ReviewSection.vue";
import { Checkbox } from "@/components/ui/checkbox";

// Section 06 of the review screen (spec #195): the servers of the .mcp.json of the repository, each with what it runs or
// the address it reaches and the tokens it uses. Only those ticked are approved, none by default; one Claude Code could
// not start cannot be ticked.
defineProps<{
  servers: PlanMcpServer[];
  locked?: boolean;
}>();
const approved = defineModel<string[]>("approved", { required: true });

const { t } = useI18n();

function toggle(server: string, on: boolean | "indeterminate") {
  const others = approved.value.filter((each) => each !== server);
  approved.value = on === true ? [...others, server] : others;
}

/** What a server runs, or the address it reaches. */
const target = (server: PlanMcpServer) => server.config.url ?? [server.config.command, ...(server.config.args ?? [])].join(" ");
</script>

<template>
  <ReviewSection :index="6" :title="t('repositories.sections.mcp')" id="review-mcp" :locked="locked">
    <template #meta>{{ t("repositories.mcpMeta") }}</template>
    <p v-if="servers.length === 0" class="text-sm text-mute">{{ t("repositories.noMcp") }}</p>
    <ul v-else class="flex flex-col">
      <li v-for="server in servers" :key="server.name" class="flex items-start gap-3 border-t border-line py-3 first:border-t-0">
        <Checkbox
          :id="`mcp-${server.name}`"
          class="mt-0.5"
          :disabled="server.error !== null"
          :model-value="approved.includes(server.name)"
          @update:model-value="(on) => toggle(server.name, on)"
        />
        <label :for="`mcp-${server.name}`" class="flex min-w-0 flex-col gap-1">
          <span class="font-mono text-sm text-ink">{{ server.name }}</span>
          <span class="font-mono text-xs break-all text-faint">
            {{ target(server) }}<template v-if="server.variables.length"> · {{ t("repositories.usesToken", { names: server.variables.join(", ") }) }}</template>
          </span>
          <span v-if="server.error" class="text-xs text-bad">{{ server.error }}</span>
        </label>
      </li>
    </ul>
  </ReviewSection>
</template>
