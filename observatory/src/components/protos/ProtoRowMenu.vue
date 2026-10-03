<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { Ellipsis, Play, RotateCw, Square, Trash2 } from "@lucide/vue";
import type { Proto } from "../../../shared/protos";
import DeleteProtoDialog from "@/components/protos/DeleteProtoDialog.vue";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useActionsStore } from "@/stores/actions";

// The menu "…" of a Proto: start, stop, restart, delete, without opening it.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const actions = useActionsStore();
const deleting = ref(false);
const startable = () => !props.proto.error && props.proto.services.length > 0;
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger as-child>
      <Button variant="ghost" size="icon-sm" :aria-label="t('common.moreActions', { name: proto.name })">
        <Ellipsis />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end">
      <DropdownMenuItem :disabled="!startable() || actions.running(proto.name) || proto.status === 'running'" @select="actions.run(proto.name, 'start')">
        <Play />
        {{ t("activity.verbs.start") }}
      </DropdownMenuItem>
      <DropdownMenuItem :disabled="!startable() || actions.running(proto.name) || proto.status === 'stopped'" @select="actions.run(proto.name, 'stop')">
        <Square />
        {{ t("activity.verbs.stop") }}
      </DropdownMenuItem>
      <DropdownMenuItem :disabled="!startable() || actions.running(proto.name)" @select="actions.run(proto.name, 'restart')">
        <RotateCw />
        {{ t("activity.verbs.restart") }}
      </DropdownMenuItem>
      <DropdownMenuSeparator />
      <DropdownMenuItem variant="destructive" :disabled="actions.running(proto.name)" @select="deleting = true">
        <Trash2 />
        {{ t("proto.deleteProto", { name: proto.name }) }}
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
  <DeleteProtoDialog v-model:open="deleting" :proto="proto" />
</template>
