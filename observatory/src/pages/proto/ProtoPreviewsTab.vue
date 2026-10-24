<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Translation, useI18n } from "vue-i18n";
import { LoaderCircle } from "@lucide/vue";
import type { PreviewProposal, Proto } from "../../../shared/protos";
import MonoLabel from "@/components/equinox/MonoLabel.vue";
import SideCard from "@/components/proto-page/SideCard.vue";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";
import { sharingGuests } from "@/lib/proto-tabs";
import { useActionsStore } from "@/stores/actions";
import { useGuestsStore } from "@/stores/guests";
import { useSkyStore } from "@/stores/sky";

// The Previews of a Proto (spec #195, mockup Proto-previews): those exposed, each with its service and its port, who
// opens it (its Guests, MFA or not) and Unexpose; beside them the form that exposes a service, on the subdomain and the
// port the CLI proposes, both editable. The CLI checks them: its refusal shows in a notification, as is.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const actions = useActionsStore();
const guests = useGuestsStore();
const sky = useSkyStore();
const busy = computed(() => actions.running(props.proto.name));

/** Who opens the Previews of the Proto besides the owner: its Guests now, and whether they pass MFA too; null until read. */
const sharing = computed(() => {
  const view = guests.view;
  if (!view) return null;
  return { guests: sharingGuests(view.guests, props.proto.name, sky.now).length, mfa: view.protos[props.proto.name]?.requireMfa ?? false };
});
const exposed = computed(() => new Set(props.proto.previews.map((preview) => preview.service)));
const hostOf = (url: string) => new URL(url).host;

const service = ref("");
const subdomain = ref("");
const port = ref("");
const proposal = ref<PreviewProposal | null>(null);
const proposalError = ref("");
const proposing = ref(false);
// The service whose proposal is awaited: a slower answer for a service chosen before is dropped.
let asked = "";

async function choose(name: string) {
  service.value = name;
  proposal.value = null;
  proposalError.value = "";
  if (!name) return;
  asked = name;
  proposing.value = true;
  const base = `/protos/${encodeURIComponent(props.proto.name)}/services/${encodeURIComponent(name)}`;
  try {
    const answer = await api<{ proposal: PreviewProposal }>(`${base}/preview`);
    if (asked !== name) return;
    proposal.value = answer.proposal;
    subdomain.value = answer.proposal.subdomain;
    port.value = answer.proposal.port === null ? "" : String(answer.proposal.port);
  } catch (error) {
    if (asked === name) proposalError.value = errorMessage(error);
  } finally {
    if (asked === name) proposing.value = false;
  }
}

/** The first service not exposed yet, else the first one: exposing it again changes it. */
function firstService() {
  return (props.proto.services.find((candidate) => !exposed.value.has(candidate.name)) ?? props.proto.services[0])?.name ?? "";
}

watch(() => props.proto.name, () => void choose(firstService()), { immediate: true });

const canExpose = computed(
  () => !busy.value && proposal.value !== null && subdomain.value.trim() !== "" && /^\d+$/.test(port.value.trim()),
);

async function expose() {
  if (!canExpose.value) return;
  const done = await actions.run(props.proto.name, "expose", service.value, {
    subdomain: subdomain.value.trim(),
    port: Number(port.value.trim()),
  });
  if (done) void choose(firstService());
}

/** The fields of the form: raised, as the inputs of Equinox. */
const selectClass =
  "h-10 w-full min-w-0 rounded-md bg-raise-2 px-3 text-sm text-ink shadow-[inset_0_0_0_1px_var(--line)] outline-none focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-highlight max-md:h-11";
</script>

<template>
  <TabColumns>
    <TabSection id="proto-previews" :title="t('previews.exposedTitle')">
      <template #meta>{{ t("previews.behindAccess") }}</template>
      <p v-if="proto.previews.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">{{ t("previews.none") }}</p>
      <ul v-else class="m-0 list-none border-b border-line p-0">
        <li v-for="preview in proto.previews" :key="preview.url" class="flex min-h-13 flex-wrap items-center gap-3.5 border-t border-line py-3">
          <span class="flex min-w-0 flex-[1_1_260px] flex-col gap-1.5">
            <a :href="preview.url" target="_blank" rel="noopener noreferrer" class="font-display text-[17px] leading-none font-semibold break-all no-underline hover:underline">
              {{ hostOf(preview.url) }} ↗
            </a>
            <span class="eq-mono text-faint">
              <template v-if="preview.service">{{ t("previews.madeByNebula", { service: preview.service, port: preview.port ?? "—" }) }}</template>
              <template v-else>{{ t("previews.routeByHand") }}</template>
            </span>
          </span>
          <span v-if="sharing" class="text-[13px] text-mute">
            {{ t("previews.guests", { n: sharing.guests }, sharing.guests) }} · {{ sharing.mfa ? t("previews.mfaOn") : t("previews.mfaOff") }}
          </span>
          <!-- A route of an override that nebula did not generate is the user's: nebula never removes it. -->
          <Button
            v-if="preview.service"
            variant="outline"
            size="sm"
            class="max-md:h-11"
            :disabled="busy"
            :aria-label="t('previews.unexpose', { service: preview.service })"
            @click="actions.run(proto.name, 'unexpose', preview.service)"
          >
            {{ t("previews.unexposeButton") }}
          </Button>
        </li>
      </ul>
      <Translation keypath="previews.note" tag="p" scope="global" class="m-0 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] leading-normal text-mute">
        <template #name>{{ proto.name }}</template>
        <template #file><span class="eq-mono">compose.override.yml</span></template>
      </Translation>
    </TabSection>

    <template #aside>
      <SideCard id="proto-expose" as="form" :title="t('previews.exposeTitle')" @submit.prevent="expose">
        <p class="m-0 text-[13px] text-mute">{{ t("previews.exposeDescription") }}</p>
        <p v-if="proto.services.length === 0" class="m-0 text-sm text-mute">{{ t("previews.noService") }}</p>
        <template v-else>
          <MonoLabel as="label" for="preview-service">{{ t("previews.service") }}</MonoLabel>
          <select id="preview-service" :value="service" :class="selectClass" @change="choose(($event.target as HTMLSelectElement).value)">
            <option v-for="candidate in proto.services" :key="candidate.name" :value="candidate.name">
              {{ exposed.has(candidate.name) ? t("previews.alreadyExposedOption", { service: candidate.name }) : candidate.name }}
            </option>
          </select>
          <p v-if="proposing" class="m-0 flex items-center gap-2 text-sm text-mute" role="status">
            <LoaderCircle class="size-4 animate-spin" aria-hidden="true" />
            {{ t("previews.proposing") }}
          </p>
          <p v-else-if="proposalError" class="m-0 text-sm break-words whitespace-pre-line text-bad" role="alert">{{ proposalError }}</p>
          <template v-if="proposal">
            <p v-if="proposal.exposed" class="m-0 text-[13px] text-mute">{{ t("previews.alreadyExposed") }}</p>
            <MonoLabel as="label" for="preview-subdomain">{{ t("previews.subdomain") }}</MonoLabel>
            <div class="flex items-center gap-1.5">
              <Input id="preview-subdomain" v-model="subdomain" class="min-w-0 flex-1 max-md:h-11" autocapitalize="none" autocomplete="off" spellcheck="false" required />
              <span class="eq-mono shrink-0 text-faint">.{{ proposal.domain }}</span>
            </div>
            <p v-if="proposal.subdomain_error && subdomain.trim() === proposal.subdomain" class="m-0 text-[13px] break-words text-warn">
              {{ proposal.subdomain_error }}
            </p>
            <MonoLabel as="label" for="preview-port">{{ t("previews.portLabel") }}</MonoLabel>
            <Input id="preview-port" v-model="port" class="max-md:h-11" inputmode="numeric" autocomplete="off" required />
            <span class="text-xs text-faint">
              {{ proposal.ports.length > 0 ? t("previews.declared", { ports: proposal.ports.join(", ") }) : t("previews.declaresNone") }}
            </span>
          </template>
          <Button type="submit" class="max-md:h-11" :disabled="!canExpose">
            <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
            {{ t("previews.expose") }}
          </Button>
        </template>
      </SideCard>
    </template>
  </TabColumns>
</template>
