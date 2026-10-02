<script setup lang="ts">
import { computed } from "vue";
import { CircleCheck, CircleX, LoaderCircle, Play, RotateCw, Square } from "@lucide/vue";
import type { Proto } from "../../shared/protos";
import { Button } from "@/components/ui/button";
import { useActionsStore } from "@/stores/actions";

// Start, stop or restart the containers of a Proto, and how the last action went.
const props = defineProps<{ proto: Proto }>();

const actions = useActionsStore();
const state = computed(() => actions.states[props.proto.name]);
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
    <p
      v-if="state"
      class="flex items-start gap-1.5 text-sm"
      :class="state.status === 'failed' ? 'text-destructive' : 'text-muted-foreground'"
      :role="state.status === 'failed' ? 'alert' : 'status'"
    >
      <LoaderCircle v-if="state.status === 'running'" class="mt-0.5 size-4 shrink-0 animate-spin" aria-hidden="true" />
      <CircleCheck v-else-if="state.status === 'succeeded'" class="mt-0.5 size-4 shrink-0 text-emerald-500" aria-hidden="true" />
      <CircleX v-else class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span class="break-words whitespace-pre-line">{{ state.message }}</span>
    </p>
  </div>
</template>
