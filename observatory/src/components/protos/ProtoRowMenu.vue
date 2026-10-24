<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { toast } from "vue-sonner";
import { Code, Copy, Ellipsis, Play, RotateCw, Square, Trash2 } from "@lucide/vue";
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
import { useOpenCode } from "@/lib/open-code";
import { useActionsStore } from "@/stores/actions";

// The menu "…" of a row of the list of the Protos (spec #195): start it or stop it (the one that applies), restart it,
// open its code-server, copy the URL of its Preview (one item per Preview when it has several), then delete it after
// typing its name, as on its page. Its Charts are a tab of its page, not an item here.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const actions = useActionsStore();
const openCode = useOpenCode();
const deleting = ref(false);

const busy = computed(() => actions.running(props.proto.name));
/** Whether its compose can be started, stopped or restarted: readable, with a service. */
const startable = computed(() => !props.proto.error && props.proto.services.length > 0);
const stopped = computed(() => props.proto.status === "stopped");

function hostOf(url: string) {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

async function copy(url: string) {
  try {
    await navigator.clipboard.writeText(url);
    toast.success(t("protos.menu.copied", { url }));
  } catch {
    // The browser may refuse the clipboard: the URL stays in the Previews column and on the page of the Proto.
    toast.error(t("protos.menu.copyFailed"));
  }
}
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger as-child>
      <Button variant="ghost" size="icon" class="relative z-10 size-11 text-mute md:size-10" :aria-label="t('protos.menu.label', { name: proto.name })">
        <Ellipsis class="size-[18px]" />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end" class="w-64">
      <DropdownMenuItem v-if="stopped" :disabled="!startable || busy" @select="actions.run(proto.name, 'start')">
        <Play />
        {{ t("activity.verbs.start") }}
      </DropdownMenuItem>
      <DropdownMenuItem v-else :disabled="!startable || busy" @select="actions.run(proto.name, 'stop')">
        <Square />
        {{ t("activity.verbs.stop") }}
      </DropdownMenuItem>
      <DropdownMenuItem :disabled="!startable || busy" @select="actions.run(proto.name, 'restart')">
        <RotateCw />
        {{ t("activity.verbs.restart") }}
      </DropdownMenuItem>
      <DropdownMenuItem :disabled="busy" @select="openCode(proto)">
        <Code />
        {{ t("protos.menu.openCode") }}
      </DropdownMenuItem>
      <DropdownMenuItem v-if="proto.previews.length <= 1" :disabled="proto.previews.length === 0" @select="copy(proto.previews[0]!.url)">
        <Copy />
        {{ t("protos.menu.copyPreview") }}
      </DropdownMenuItem>
      <template v-else>
        <DropdownMenuItem v-for="preview in proto.previews" :key="preview.url" @select="copy(preview.url)">
          <Copy />
          <span class="truncate">{{ t("protos.menu.copyHost", { host: hostOf(preview.url) }) }}</span>
        </DropdownMenuItem>
      </template>
      <DropdownMenuSeparator />
      <DropdownMenuItem variant="destructive" :disabled="busy" @select="deleting = true">
        <Trash2 />
        {{ t("protos.menu.delete", { name: proto.name }) }}
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
  <DeleteProtoDialog v-model:open="deleting" :proto="proto" />
</template>
