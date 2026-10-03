<script setup lang="ts">
import { ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { toast } from "vue-sonner";
import { WifiOff } from "@lucide/vue";
import { useProtosStore } from "@/stores/protos";

// Says when the live connection to the server is lost, then when it is back: what shows is then up to
// date again. A short cut of under two seconds says nothing.
const { t } = useI18n();
const protos = useProtosStore();
const lost = ref(false);
let wasConnected = false;
let timer: ReturnType<typeof setTimeout> | null = null;

watch(
  () => protos.connected,
  (connected) => {
    if (timer) clearTimeout(timer);
    timer = null;
    if (connected) {
      if (lost.value) toast.success(t("live.back"));
      lost.value = false;
      wasConnected = true;
    } else if (wasConnected) {
      timer = setTimeout(() => (lost.value = true), 2000);
    }
  },
);
</script>

<template>
  <Transition name="page">
    <div
      v-if="lost"
      class="flex items-center gap-2 border-b border-warning/40 bg-warning/10 px-4 py-2 text-sm text-foreground"
      role="status"
    >
      <WifiOff class="size-4 shrink-0 text-warning" aria-hidden="true" />
      {{ t("live.lost") }}
    </div>
  </Transition>
</template>
