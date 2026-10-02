<script setup lang="ts">
import { computed, ref } from "vue";
import { Plus } from "@lucide/vue";
import ActionStatus from "@/components/ActionStatus.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActionsStore } from "@/stores/actions";

// Creates a Proto as nebula proto create does: its repository, its folder and its Claude session. The
// CLI alone judges the name: its refusal (invalid, reserved or taken) shows as is.
const actions = useActionsStore();
const open = ref(false);
const name = ref("");
// The Proto of the last creation asked here: its outcome stays shown, whatever runs elsewhere.
const created = ref<string | null>(null);
const state = computed(() => {
  const last = created.value === null ? undefined : actions.states[created.value];
  return last?.target.action === "create" ? last : undefined;
});
// One creation at a time: it takes a few seconds (GitHub, then the session).
const busy = computed(() => state.value?.status === "running");

async function create() {
  const proto = name.value.trim();
  if (!proto || busy.value) return;
  created.value = proto;
  if (await actions.run(proto, "create", null, { name: proto })) {
    name.value = "";
    open.value = false;
  }
}
</script>

<template>
  <Card class="gap-4">
    <CardHeader>
      <CardTitle class="text-lg">New Proto</CardTitle>
      <CardDescription>A private repository on GitHub, a folder on the server and its own Claude session.</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-4">
      <Button v-if="!open" variant="outline" size="sm" class="w-fit" @click="open = true">
        <Plus aria-hidden="true" />
        Create a Proto
      </Button>
      <form v-else class="grid gap-4" @submit.prevent="create">
        <div class="grid gap-2">
          <Label for="new-proto-name">Name</Label>
          <Input
            id="new-proto-name"
            v-model="name"
            autocapitalize="none"
            autocomplete="off"
            spellcheck="false"
            required
          />
          <p class="text-sm text-muted-foreground">
            Lowercase letters, digits and dashes: it is also the subdomain of its first Preview.
          </p>
        </div>
        <div class="flex flex-wrap gap-2">
          <Button type="submit" size="sm" :disabled="busy || name.trim() === ''">Create</Button>
          <Button type="button" variant="ghost" size="sm" @click="open = false">Cancel</Button>
        </div>
      </form>
      <ActionStatus v-if="state" :state="state" />
    </CardContent>
  </Card>
</template>
