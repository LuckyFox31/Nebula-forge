<script setup lang="ts">
import { computed } from "vue";
import { Play, RotateCw, Square } from "@lucide/vue";
import { NURSERY, sessionAction } from "../../shared/activity";
import ActionStatus from "@/components/ActionStatus.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { useActionsStore } from "@/stores/actions";

// The state of the Claude session of a Proto, or of the Nursery (NURSERY), with its actions and how
// the last of them went. The Nursery is never cut from here: no Stop, which the CLI refuses anyway,
// and no Restart; only Start, should it not run.
const props = defineProps<{ name: string; session: string }>();

const actions = useActionsStore();
const nursery = computed(() => props.name === NURSERY);
const state = computed(() => {
  const last = actions.states[props.name];
  // Those on the containers and the Previews show next to them.
  return last && sessionAction(last.target.action) ? last : undefined;
});
const busy = computed(() => actions.running(props.name));
</script>

<template>
  <div class="grid gap-2">
    <div class="flex flex-wrap items-center gap-2">
      <StateBadge :state="session" :label="`Claude ${session}`" />
      <Button
        variant="outline"
        size="sm"
        :disabled="busy || session === 'active'"
        @click="actions.run(name, 'session-start')"
      >
        <Play aria-hidden="true" />
        Start
      </Button>
      <Button
        v-if="!nursery"
        variant="outline"
        size="sm"
        :disabled="busy || session === 'inactive'"
        @click="actions.run(name, 'session-stop')"
      >
        <Square aria-hidden="true" />
        Stop
      </Button>
      <Button v-if="!nursery" variant="outline" size="sm" :disabled="busy" @click="actions.run(name, 'session-restart')">
        <RotateCw aria-hidden="true" />
        Restart
      </Button>
    </div>
    <ActionStatus v-if="state" :state="state" />
  </div>
</template>
