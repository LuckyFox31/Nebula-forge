<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, TriangleAlert } from "@lucide/vue";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

// A confirmation of the Observatory, never a window of the browser. A deletion asks to type the name
// again (typed): a mistaken tap deletes nothing. The dialog stays open while the action runs, and
// closes once it succeeded; a failure shows in a notification.
const open = defineModel<boolean>("open", { required: true });
const props = defineProps<{
  title: string;
  description?: string;
  confirm: string;
  destructive?: boolean;
  /** The name to type again before confirming. */
  typed?: string;
  busy?: boolean;
  /** Whether what the dialog holds is not ready to be confirmed, a field of it invalid. */
  disabled?: boolean;
}>();
const emit = defineEmits<{ confirm: [] }>();
const { t } = useI18n();
const typedValue = ref("");
const id = `confirm-${Math.random().toString(36).slice(2)}`;
const ready = computed(() => !props.busy && !props.disabled && (props.typed === undefined || typedValue.value === props.typed));

watch(open, (value) => {
  if (value) typedValue.value = "";
});

function submit() {
  if (ready.value) emit("confirm");
}
</script>

<template>
  <AlertDialog v-model:open="open">
    <AlertDialogContent>
      <form class="grid gap-4" @submit.prevent="submit">
        <AlertDialogHeader>
          <AlertDialogTitle class="flex items-center gap-2">
            <TriangleAlert v-if="destructive" class="size-5 shrink-0 text-destructive" aria-hidden="true" />
            {{ title }}
          </AlertDialogTitle>
          <AlertDialogDescription v-if="description">{{ description }}</AlertDialogDescription>
        </AlertDialogHeader>
        <slot />
        <div v-if="typed !== undefined" class="grid gap-2">
          <Label :for="id">{{ t("common.typeToConfirm", { name: typed }) }}</Label>
          <Input :id="id" v-model="typedValue" autocapitalize="none" autocomplete="off" spellcheck="false" required />
        </div>
        <AlertDialogFooter>
          <AlertDialogCancel type="button" :disabled="busy">{{ t("common.cancel") }}</AlertDialogCancel>
          <Button type="submit" :variant="destructive ? 'destructive' : 'default'" :disabled="!ready">
            <LoaderCircle v-if="busy" class="animate-spin" />
            <slot name="icon" />
            {{ confirm }}
          </Button>
        </AlertDialogFooter>
      </form>
    </AlertDialogContent>
  </AlertDialog>
</template>
