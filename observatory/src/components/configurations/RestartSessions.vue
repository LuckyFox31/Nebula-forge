<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, RotateCw } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { restartSessions } from "@/lib/configurations";
import { useActionsStore } from "@/stores/actions";
import { useProtosStore } from "@/stores/protos";

// The sessions that started before the last change of the configuration of Claude (spec #195, mockup
// Config): a session reads it only once restarted, and Nebula restarts nothing by itself. Global: a warn
// card listing the Nursery and each Proto concerned, each with its Restart. Of a Proto: one line, its
// session alone. Nothing shows when every session runs with the last change.
const props = defineProps<{
  /** The Proto of the tab; null on the page Configurations. */
  proto: string | null;
}>();

const { t } = useI18n();
const protos = useProtosStore();
const actions = useActionsStore();
const sessions = computed(() => restartSessions(protos.protos ?? [], protos.nursery, props.proto ?? undefined));

function restart(name: string) {
  return actions.run(name, "session-restart");
}
</script>

<template>
  <section
    v-if="proto === null && sessions.length"
    class="flex min-w-0 flex-col gap-3.5 rounded-card bg-warn-soft p-5 shadow-[inset_0_0_0_1px_var(--warn)]"
    aria-labelledby="restart-sessions"
    role="status"
  >
    <h2 id="restart-sessions" class="m-0 font-display text-lg leading-none font-semibold">{{ t("configurations.restart.title") }}</h2>
    <p class="m-0 text-[13px] leading-normal text-mute">{{ t("configurations.restart.description") }}</p>
    <ul class="m-0 flex list-none flex-col gap-2.5 p-0">
      <li v-for="session in sessions" :key="session.name" class="flex items-center gap-2.5">
        <span class="min-w-0 flex-1 truncate text-sm">{{ session.nursery ? "Nursery" : session.name }}</span>
        <Button
          variant="outline"
          size="sm"
          class="h-8 max-md:h-11"
          :disabled="actions.running(session.name)"
          :aria-label="t('configurations.restart.one', { name: session.nursery ? 'Nursery' : session.name })"
          @click="restart(session.name)"
        >
          <LoaderCircle v-if="actions.running(session.name)" class="animate-spin" />
          {{ t("configurations.restart.button") }}
        </Button>
      </li>
    </ul>
  </section>
  <div
    v-else-if="proto !== null && sessions.length"
    class="flex flex-wrap items-center gap-2.5 rounded-xl bg-warn-soft px-3.5 py-3 text-[13px] shadow-[inset_0_0_0_1px_var(--warn)]"
    role="status"
  >
    <span class="min-w-0 flex-1">{{ t("configurations.restart.proto") }}</span>
    <Button variant="outline" size="sm" class="h-8 max-md:h-11" :disabled="actions.running(proto)" @click="restart(proto)">
      <LoaderCircle v-if="actions.running(proto)" class="animate-spin" />
      <RotateCw v-else />
      {{ t("configurations.restart.session") }}
    </Button>
  </div>
</template>
