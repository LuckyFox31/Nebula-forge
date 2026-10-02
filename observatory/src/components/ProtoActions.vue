<script setup lang="ts">
import { computed } from "vue";
import { Play, RotateCw, Square } from "@lucide/vue";
import { PROTO_ACTIONS } from "../../shared/activity";
import type { Proto } from "../../shared/protos";
import ActionStatus from "@/components/ActionStatus.vue";
import { Button } from "@/components/ui/button";
import { useActionsStore } from "@/stores/actions";

// Start, stop or restart the containers of a Proto, and how the last of these actions went.
const props = defineProps<{ proto: Proto }>();

const actions = useActionsStore();
const state = computed(() => {
  const last = actions.states[props.proto.name];
  // Those on the Previews show next to them.
  return last && (PROTO_ACTIONS as readonly string[]).includes(last.target.action) ? last : undefined;
});
const busy = computed(() => actions.running(props.proto.name));
</script>

<template>
  <div class="grid gap-2">
    <div class="flex flex-wrap gap-2">
      <Button
        variant="outline"
        size="sm"
        :disabled="busy || proto.status === 'running'"
        @click="actions.run(proto.name, 'start')"
      >
        <Play aria-hidden="true" />
        Start
      </Button>
      <Button
        variant="outline"
        size="sm"
        :disabled="busy || proto.status === 'stopped'"
        @click="actions.run(proto.name, 'stop')"
      >
        <Square aria-hidden="true" />
        Stop
      </Button>
      <Button variant="outline" size="sm" :disabled="busy" @click="actions.run(proto.name, 'restart')">
        <RotateCw aria-hidden="true" />
        Restart
      </Button>
    </div>
    <ActionStatus v-if="state" :state="state" />
  </div>
</template>
