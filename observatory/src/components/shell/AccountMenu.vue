<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { toast } from "vue-sonner";
import { CircleUser, LogOut, MonitorSmartphone } from "@lucide/vue";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ApiError, errorMessage } from "@/lib/api";
import { useSessionStore } from "@/stores/session";

// Signing out this Device, or every Device after a confirmation: a lost phone is signed out.
const { t } = useI18n();
const session = useSessionStore();
const router = useRouter();
const confirming = ref(false);
const pending = ref(false);

async function logout(everywhere: boolean) {
  pending.value = true;
  try {
    await session.logout(everywhere);
  } catch (caught) {
    // Already signed out, from another Device for instance: nothing more to do.
    if (!(caught instanceof ApiError && caught.status === 401)) {
      toast.error(errorMessage(caught));
      pending.value = false;
      return;
    }
    session.closed();
  }
  pending.value = false;
  confirming.value = false;
  await router.replace({ name: "login" });
}
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger as-child>
      <Button variant="ghost" size="icon" :aria-label="t('account.label')">
        <CircleUser />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end" class="min-w-52">
      <DropdownMenuLabel>{{ t("account.label") }}</DropdownMenuLabel>
      <DropdownMenuSeparator />
      <DropdownMenuItem :disabled="pending" @select="logout(false)">
        <LogOut />
        {{ t("account.signOut") }}
      </DropdownMenuItem>
      <DropdownMenuItem variant="destructive" :disabled="pending" @select="confirming = true">
        <MonitorSmartphone />
        {{ t("account.signOutEverywhere") }}
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>

  <AlertDialog v-model:open="confirming">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{{ t("account.everywhereTitle") }}</AlertDialogTitle>
        <AlertDialogDescription>{{ t("account.everywhereDescription") }}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel :disabled="pending">{{ t("account.cancel") }}</AlertDialogCancel>
        <AlertDialogAction
          class="bg-destructive text-white hover:bg-destructive/90"
          :disabled="pending"
          @click.prevent="logout(true)"
        >
          <MonitorSmartphone />
          {{ t("account.signOutEverywhere") }}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
