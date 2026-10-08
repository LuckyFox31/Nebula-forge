<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { ShieldAlert, ShieldQuestion } from "@lucide/vue";
import type { Proto } from "../../../shared/protos";
import { Badge } from "@/components/ui/badge";

// Shown wherever a Proto is (ADR 0030): a Privileged Proto weakens the isolation of Nebula, and is never forgotten;
// a request waits for the owner. Nothing for an ordinary Proto.
defineProps<{ proto: Pick<Proto, "privileged" | "privileged_request"> }>();
const { t } = useI18n();
</script>

<template>
  <Badge
    v-if="proto.privileged"
    variant="outline"
    class="gap-1 border-warning/50 font-normal text-warning"
    :title="t('privileged.badgeHint')"
  >
    <ShieldAlert class="size-3" aria-hidden="true" />
    {{ t("privileged.badge") }}
  </Badge>
  <Badge
    v-else-if="proto.privileged_request"
    variant="outline"
    class="gap-1 font-normal text-muted-foreground"
    :title="t('privileged.requestHint')"
  >
    <ShieldQuestion class="size-3" aria-hidden="true" />
    {{ t("privileged.requested") }}
  </Badge>
</template>
