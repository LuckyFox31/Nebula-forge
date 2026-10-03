<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { Trash2 } from "@lucide/vue";
import type { Proto } from "../../../shared/protos";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { useActionsStore } from "@/stores/actions";

// Deletes a Proto once its name is typed again: its Claude session, its containers, its Previews and
// its folder; its volumes only when ticked. Its repository on GitHub stays, and so does the last backup.
const open = defineModel<boolean>("open", { required: true });
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const actions = useActionsStore();
const router = useRouter();
const volumes = ref(false);

async function remove() {
  const action = volumes.value ? "delete-with-volumes" : "delete";
  if (await actions.run(props.proto.name, action, null, { confirm: props.proto.name, volumes: volumes.value })) {
    open.value = false;
    volumes.value = false;
    await router.push({ name: "protos" });
  }
}
</script>

<template>
  <ConfirmDialog
    v-model:open="open"
    destructive
    :title="t('proto.deleteTitle', { name: proto.name })"
    :description="t('proto.dangerDescription')"
    :confirm="t('proto.deleteProto', { name: proto.name })"
    :typed="proto.name"
    :busy="actions.running(proto.name)"
    @confirm="remove"
  >
    <template #icon><Trash2 /></template>
    <ul class="grid list-disc gap-1 pl-5 text-sm text-muted-foreground">
      <li>{{ proto.github ? t("proto.deleteGithub") : t("proto.deleteNoGithub") }}</li>
      <li>{{ t("proto.deleteBackup") }}</li>
    </ul>
    <div class="flex items-start gap-2">
      <Checkbox id="delete-proto-volumes" v-model="volumes" class="mt-0.5" />
      <Label for="delete-proto-volumes" class="text-sm leading-snug font-normal">{{ t("proto.deleteVolumes") }}</Label>
    </div>
  </ConfirmDialog>
</template>
