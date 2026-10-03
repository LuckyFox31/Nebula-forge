<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, Plus } from "@lucide/vue";
import ActionStatus from "@/components/ActionStatus.vue";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActionsStore } from "@/stores/actions";

// Creates a Proto as nebula proto create does: its repository, its folder and its Claude session. The
// CLI alone judges the name: its refusal (invalid, reserved or taken) shows as is, in the dialog.
withDefaults(defineProps<{ variant?: "default" | "outline"; size?: "default" | "sm" }>(), { variant: "default", size: "sm" });
const { t } = useI18n();
const actions = useActionsStore();
const open = ref(false);
const name = ref("");
const created = ref<string | null>(null);
const state = computed(() => {
  const last = created.value === null ? undefined : actions.states[created.value];
  return last?.target.action === "create" ? last : undefined;
});
const busy = computed(() => state.value?.status === "running");

async function create() {
  const proto = name.value.trim();
  if (!proto || busy.value) return;
  created.value = proto;
  if (await actions.run(proto, "create", null, { name: proto })) {
    name.value = "";
    created.value = null;
    open.value = false;
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogTrigger as-child>
      <Button :variant="variant" :size="size">
        <Plus />
        {{ t("newProto.open") }}
      </Button>
    </DialogTrigger>
    <DialogContent class="sm:max-w-md">
      <form class="grid gap-4" @submit.prevent="create">
        <DialogHeader>
          <DialogTitle>{{ t("newProto.title") }}</DialogTitle>
          <DialogDescription>{{ t("newProto.description") }}</DialogDescription>
        </DialogHeader>
        <div class="grid gap-2">
          <Label for="new-proto-name">{{ t("newProto.name") }}</Label>
          <Input id="new-proto-name" v-model="name" autocapitalize="none" autocomplete="off" spellcheck="false" required />
          <p class="text-sm text-muted-foreground">{{ t("newProto.hint") }}</p>
        </div>
        <ActionStatus v-if="state && state.status === 'failed'" :state="state" />
        <DialogFooter>
          <Button type="button" variant="ghost" @click="open = false">{{ t("newProto.cancel") }}</Button>
          <Button type="submit" :disabled="busy || name.trim() === ''">
            <LoaderCircle v-if="busy" class="animate-spin" />
            {{ t("newProto.create") }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
