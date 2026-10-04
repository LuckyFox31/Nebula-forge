<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, Play, RotateCw, Square, TriangleAlert } from "@lucide/vue";
import { NURSERY } from "../../shared/activity";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { useActionsStore } from "@/stores/actions";

// The state of the Claude session of a Proto, or of the Nursery (NURSERY), with its actions; how they
// went shows as a notification. The Nursery is never cut from here: no Stop, which the CLI refuses
// anyway, and no Restart; only Start, should it not run, and Restart once it must read a change of the
// configuration of Claude. "Restart needed" shows until the session restarts: never by itself.
// badge: false when the card shows the state itself; full: the buttons share the whole width.
const props = withDefaults(defineProps<{ name: string; session: string; restartNeeded?: boolean; badge?: boolean; full?: boolean }>(), {
  restartNeeded: false,
  badge: true,
  full: false,
});

const { t } = useI18n();
const actions = useActionsStore();
const nursery = computed(() => props.name === NURSERY);
const busy = computed(() => actions.running(props.name));
const label = computed(() => `${t("session.label")} · ${t(`session.${props.session}`, props.session)}`);
</script>

<template>
  <div class="grid gap-2">
    <p v-if="restartNeeded" class="flex items-start gap-1.5 text-sm text-amber-700 dark:text-amber-400" role="status">
      <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      {{ t("session.restartNeeded") }}
    </p>
    <div :class="full ? 'grid auto-cols-fr grid-flow-col gap-2' : 'flex flex-wrap items-center gap-2'">
      <StateBadge v-if="badge" :state="session" :label="label" />
      <LoaderCircle v-if="busy && !full" class="size-4 animate-spin text-muted-foreground" aria-hidden="true" />
      <!-- The Nursery always runs: its Start shows only should it not. -->
      <Button
        v-if="!nursery || session !== 'active'"
        variant="outline"
        size="sm"
        :disabled="busy || session === 'active'"
        @click="actions.run(name, 'session-start')"
      >
        <Play />
        {{ t("session.start") }}
      </Button>
      <Button
        v-if="!nursery"
        variant="outline"
        size="sm"
        :disabled="busy || session === 'inactive'"
        @click="actions.run(name, 'session-stop')"
      >
        <Square />
        {{ t("session.stop") }}
      </Button>
      <Button
        v-if="!nursery || restartNeeded"
        :variant="restartNeeded ? 'default' : 'outline'"
        size="sm"
        :disabled="busy"
        @click="actions.run(name, 'session-restart')"
      >
        <RotateCw />
        {{ t("session.restart") }}
      </Button>
    </div>
  </div>
</template>
