<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";
import { ArrowLeft, CircleAlert, LoaderCircle, RotateCw } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { useActionsStore } from "@/stores/actions";
import { useProtosStore } from "@/stores/protos";

// The tab "Open code" opens at once (ADR 0031): it starts the code-server of the Proto, then goes to it by itself, once
// the CLI told that Traefik serves it, else code.<domain>/<proto>/ would still send it back to the page of the Proto.
// Its failure is shown here, with what the CLI said.
const { t } = useI18n();
const route = useRoute();
const protos = useProtosStore();
const actions = useActionsStore();
const name = computed(() => String(route.params.name));
const proto = computed(() => protos.protos?.find((candidate) => candidate.name === name.value));
const started = ref(false);
const failure = ref<string | null>(null);

async function start() {
  failure.value = null;
  started.value = false;
  if (await actions.run(name.value, "code-server-start")) started.value = true;
  else failure.value = actions.states[name.value]?.message ?? t("errors.generic");
}

// The address of the code-server comes with the state of the Protos: the first one may arrive after the start.
watch([started, proto], () => {
  if (started.value && proto.value) window.location.replace(proto.value.codeServerUrl);
});
// Started, but the state of the Protos cannot be read: the address of the code-server neither.
const shown = computed(() => failure.value ?? (started.value && protos.error ? protos.error : null));
const unknown = computed(() => protos.protos !== null && proto.value === undefined);

onMounted(() => {
  protos.listen();
  void start();
});
onUnmounted(() => protos.stop());
</script>

<template>
  <div class="fixed inset-0 flex items-center justify-center bg-background p-4">
    <div class="grid w-full max-w-md justify-items-center gap-4 text-center">
      <template v-if="unknown">
        <CircleAlert class="size-6 text-destructive" aria-hidden="true" />
        <p class="text-sm" role="alert">{{ t("codeServer.unknown", { name }) }}</p>
        <Button as-child variant="outline" size="sm">
          <RouterLink :to="{ name: 'protos' }"><ArrowLeft />{{ t("nav.protos") }}</RouterLink>
        </Button>
      </template>
      <template v-else-if="shown">
        <CircleAlert class="size-6 text-destructive" aria-hidden="true" />
        <div class="grid gap-1" role="alert">
          <p class="text-sm font-medium">{{ t("codeServer.failed", { name }) }}</p>
          <p class="break-words font-mono text-xs text-destructive">{{ shown }}</p>
        </div>
        <div class="flex flex-wrap justify-center gap-2">
          <Button size="sm" @click="start"><RotateCw />{{ t("codeServer.retry") }}</Button>
          <Button as-child variant="outline" size="sm">
            <RouterLink :to="{ name: 'proto', params: { name } }"><ArrowLeft />{{ t("codeServer.back", { name }) }}</RouterLink>
          </Button>
        </div>
      </template>
      <template v-else>
        <LoaderCircle class="size-6 animate-spin text-muted-foreground" aria-hidden="true" />
        <div class="grid gap-1" role="status">
          <p class="text-sm font-medium">{{ t("codeServer.starting", { name }) }}</p>
          <p class="text-xs text-muted-foreground">{{ t("codeServer.hint") }}</p>
        </div>
      </template>
    </div>
  </div>
</template>
