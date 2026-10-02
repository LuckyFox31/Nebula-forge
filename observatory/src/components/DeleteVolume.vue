<script setup lang="ts">
import { computed, ref } from "vue";
import { Trash2 } from "@lucide/vue";
import { DOCKER_DISK } from "../../shared/activity";
import { inUse, type Volume } from "../../shared/docker";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActionsStore } from "@/stores/actions";

// Deletes a volume, and the data it holds, once its name is typed again. While a running container
// uses it, the CLI refuses: the Proto must be stopped first.
const props = defineProps<{ volume: Volume }>();
const emit = defineEmits<{ deleted: [] }>();

const actions = useActionsStore();
const open = ref(false);
const confirm = ref("");
const busy = computed(() => actions.running(DOCKER_DISK));
const running = computed(() => inUse(props.volume));
const inputId = computed(() => `delete-volume-${props.volume.name}`);

function close() {
  open.value = false;
  confirm.value = "";
}

async function remove() {
  if (confirm.value !== props.volume.name || busy.value) return;
  if (await actions.runOnDisk("volume-delete", [props.volume.name], { confirm: confirm.value })) {
    close();
    emit("deleted");
  }
}
</script>

<template>
  <p v-if="running" class="text-sm text-muted-foreground">
    A running container uses it: stop {{ volume.proto ?? "it" }} first to delete it.
  </p>
  <Button v-else-if="!open" variant="ghost" size="sm" class="w-fit text-destructive" @click="open = true">
    <Trash2 aria-hidden="true" />
    Delete
  </Button>
  <form v-else class="grid gap-3 rounded-lg border border-destructive/40 p-3" @submit.prevent="remove">
    <p class="text-sm text-muted-foreground">
      Its data is erased, such as a database. The last backup keeps a copy.
      <template v-if="volume.containers.length">Its stopped containers are removed too: the next start creates them again.</template>
    </p>
    <div class="grid gap-2">
      <Label :for="inputId">Type {{ volume.name }} to confirm</Label>
      <Input :id="inputId" v-model="confirm" autocapitalize="none" autocomplete="off" spellcheck="false" required />
    </div>
    <div class="flex flex-wrap gap-2">
      <Button type="submit" variant="destructive" size="sm" :disabled="busy || confirm !== volume.name">
        Delete {{ volume.name }}
      </Button>
      <Button type="button" variant="ghost" size="sm" @click="close">Cancel</Button>
    </div>
  </form>
</template>
