<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { LoaderCircle, ShieldAlert, TriangleAlert } from "@lucide/vue";
import type { PrivilegeVerb } from "../../../shared/protos";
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
import { useActionsStore } from "@/stores/actions";

// What the owner decides of a Privileged Proto, once the password is typed again (ADR 0030): a session alone never
// lifts the restrictions of a Proto. The password goes to the API once, never kept; the dialog closes once it succeeded,
// and a refusal (a wrong password included) shows in a notification.
const open = defineModel<boolean>("open", { required: true });
const props = defineProps<{ proto: string; verb: PrivilegeVerb }>();
const { t } = useI18n();
const actions = useActionsStore();
const password = ref("");
const id = `privilege-password-${Math.random().toString(36).slice(2)}`;
const busy = computed(() => actions.running(props.proto));
// Approving or granting lifts the restrictions: shown as a danger.
const lifts = computed(() => props.verb === "approve" || props.verb === "grant");

watch(open, () => (password.value = ""));

async function submit() {
  if (busy.value || !password.value) return;
  const typed = password.value;
  password.value = "";
  if (await actions.run(props.proto, `privileged-${props.verb}`, null, { password: typed })) open.value = false;
}
</script>

<template>
  <AlertDialog v-model:open="open">
    <AlertDialogContent>
      <form class="grid gap-4" @submit.prevent="submit">
        <AlertDialogHeader>
          <AlertDialogTitle class="flex items-center gap-2">
            <TriangleAlert v-if="lifts" class="size-5 shrink-0 text-destructive" aria-hidden="true" />
            {{ t(`privileged.dialog.${verb}.title`, { name: proto }) }}
          </AlertDialogTitle>
          <AlertDialogDescription>{{ t(`privileged.dialog.${verb}.description`, { name: proto }) }}</AlertDialogDescription>
        </AlertDialogHeader>
        <div class="grid gap-2">
          <Label :for="id">{{ t("privileged.password") }}</Label>
          <Input :id="id" v-model="password" type="password" autocomplete="current-password" required />
        </div>
        <AlertDialogFooter>
          <AlertDialogCancel type="button" :disabled="busy">{{ t("common.cancel") }}</AlertDialogCancel>
          <Button type="submit" :variant="lifts ? 'destructive' : 'default'" :disabled="busy || !password">
            <LoaderCircle v-if="busy" class="animate-spin" />
            <ShieldAlert v-else />
            {{ t(`privileged.${verb}`) }}
          </Button>
        </AlertDialogFooter>
      </form>
    </AlertDialogContent>
  </AlertDialog>
</template>
