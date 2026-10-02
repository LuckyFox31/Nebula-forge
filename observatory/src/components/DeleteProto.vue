<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { Trash2 } from "@lucide/vue";
import { isDeletion } from "../../shared/activity";
import type { Proto } from "../../shared/protos";
import ActionStatus from "@/components/ActionStatus.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActionsStore } from "@/stores/actions";

// Deletes a Proto once its name is typed again: its Claude session, its containers, its Previews and
// its folder; its volumes only when ticked. Its repository on GitHub stays, and so does the last backup.
const props = defineProps<{ proto: Proto }>();

const actions = useActionsStore();
const router = useRouter();
const open = ref(false);
const confirm = ref("");
const volumes = ref(false);
const busy = computed(() => actions.running(props.proto.name));
const state = computed(() => {
  const last = actions.states[props.proto.name];
  return last && isDeletion(last.target.action) ? last : undefined;
});

function close() {
  open.value = false;
  confirm.value = "";
  volumes.value = false;
}

async function remove() {
  if (confirm.value !== props.proto.name || busy.value) return;
  const action = volumes.value ? "delete-with-volumes" : "delete";
  if (await actions.run(props.proto.name, action, null, { confirm: confirm.value, volumes: volumes.value })) {
    await router.push({ name: "overview" });
  }
}
</script>

<template>
  <Card class="gap-4 border-destructive/40">
    <CardHeader>
      <CardTitle>Delete</CardTitle>
      <CardDescription>Stops its Claude session, removes its containers and Previews, and erases its folder.</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-4">
      <Button v-if="!open" variant="outline" size="sm" class="w-fit text-destructive" @click="open = true">
        <Trash2 aria-hidden="true" />
        Delete {{ proto.name }}
      </Button>
      <form v-else class="grid gap-4 rounded-lg border border-destructive/40 p-4" @submit.prevent="remove">
        <ul class="grid list-disc gap-1 pl-5 text-sm text-muted-foreground">
          <li v-if="proto.github">
            Its repository stays on GitHub:
            <a :href="proto.github" target="_blank" rel="noopener noreferrer" class="break-all hover:underline">{{ proto.github }}</a>.
          </li>
          <li v-else>Its repository on GitHub, if it has one, stays.</li>
          <li>The last backup keeps a copy of its folder and its volumes.</li>
        </ul>
        <label class="flex items-start gap-2 text-sm">
          <input v-model="volumes" type="checkbox" class="mt-0.5 size-4 accent-destructive" />
          <span>Erase its volumes too, and the data they hold, such as its databases.</span>
        </label>
        <div class="grid gap-2">
          <Label for="delete-proto-name">Type {{ proto.name }} to confirm</Label>
          <Input
            id="delete-proto-name"
            v-model="confirm"
            autocapitalize="none"
            autocomplete="off"
            spellcheck="false"
            required
          />
        </div>
        <div class="flex flex-wrap gap-2">
          <Button type="submit" variant="destructive" size="sm" :disabled="busy || confirm !== proto.name">
            Delete {{ proto.name }}
          </Button>
          <Button type="button" variant="ghost" size="sm" @click="close">Cancel</Button>
        </div>
      </form>
      <ActionStatus v-if="state" :state="state" />
    </CardContent>
  </Card>
</template>
