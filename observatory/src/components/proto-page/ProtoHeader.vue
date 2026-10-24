<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { ArrowUpRight, Code, GitBranch, LoaderCircle, Play, RotateCw, ShieldAlert, ShieldQuestion, Square, CircleStop } from "@lucide/vue";
import type { Proto } from "../../../shared/protos";
import ProtoAvatar from "@/components/overview/ProtoAvatar.vue";
import ProtoTabs from "@/components/proto-page/ProtoTabs.vue";
import { Button } from "@/components/ui/button";
import { useOpenCode } from "@/lib/open-code";
import { sessionTone as toneOfSession } from "@/lib/proto-list";
import { runningServices } from "@/lib/proto-tabs";
import { useActionsStore } from "@/stores/actions";

// The head of the page of a Proto (spec #195, mockup Proto): its tile and its name, then in one line its
// state, its Claude session, its services running and whether it is isolated or a Privileged Proto (a
// request waiting too); Start, Stop and Restart on the right (their icons alone on a phone); under them,
// its Previews, "Open code" (a button, never a tab: its code-server opens in a tab of its own) and its
// repository on GitHub; then the tabs. Deleting the Proto is at the bottom of its Overview.
const props = defineProps<{ proto: Proto }>();
const { t } = useI18n();
const actions = useActionsStore();
const busy = computed(() => actions.running(props.proto.name));
const startable = computed(() => !props.proto.error && props.proto.services.length > 0);
const services = computed(() => runningServices(props.proto));
const hostOf = (url: string) => new URL(url).host;

/** The dot of the state of the Proto, by status. */
const STATUS_DOT: Record<Proto["status"], string> = { running: "bg-ok", partial: "bg-warn", stopped: "bg-faint" };

/** The colour of the session in the line: ok while live, bad once failed, muted otherwise. */
const SESSION_TEXT = { ok: "text-ok", bad: "text-bad", mute: "text-mute" } as const;
const SESSION_SQUARE = { ok: "bg-ok", bad: "bg-bad", mute: "bg-faint" } as const;
const sessionTone = computed(() => SESSION_TEXT[toneOfSession(props.proto.session)]);
const sessionSquare = computed(() => SESSION_SQUARE[toneOfSession(props.proto.session)]);

/** Opens its code-server in a tab of its own (ADR 0031), started first when it does not run (lib/open-code.ts). */
const openCode = useOpenCode();
</script>

<template>
  <header class="flex flex-col gap-4">
    <div class="flex flex-wrap items-center gap-4">
      <ProtoAvatar :name="proto.name" :stopped="proto.status === 'stopped'" class="size-14 rounded-2xl text-2xl" />
      <div class="flex min-w-0 flex-col gap-2">
        <h1 class="m-0 truncate font-display text-4xl leading-none font-semibold tracking-[-0.035em] md:text-5xl">{{ proto.name }}</h1>
        <div class="flex flex-wrap items-center gap-x-3.5 gap-y-1 text-[13px] text-mute">
          <span class="inline-flex items-center gap-1.5 text-ink">
            <span class="size-2 rounded-full" :class="proto.error ? 'bg-bad' : STATUS_DOT[proto.status]" aria-hidden="true" />
            {{ proto.error ? t("status.unreadable") : t(`status.${proto.status}`) }}
          </span>
          <span class="inline-flex items-center gap-1.5" :class="sessionTone">
            <span class="size-2" :class="sessionSquare" aria-hidden="true" />
            {{ t(`proto.header.session.${proto.session}`, t("proto.header.session.unknown")) }}
          </span>
          <span v-if="services.total > 0" class="tabular-nums">{{ t("proto.header.services", { running: services.running, total: services.total }, services.total) }}</span>
          <span v-if="proto.privileged" class="inline-flex items-center gap-1 text-warn" :title="t('privileged.badgeHint')">
            <ShieldAlert class="size-3.5" aria-hidden="true" />{{ t("privileged.title") }}
          </span>
          <span v-else-if="proto.privileged_request" class="inline-flex items-center gap-1 text-highlight" :title="t('privileged.requestHint')">
            <ShieldQuestion class="size-3.5" aria-hidden="true" />{{ t("proto.header.requested") }}
          </span>
          <span v-else class="max-md:hidden">{{ t("proto.header.isolated") }}</span>
        </div>
      </div>
      <div v-if="startable" class="ml-auto flex items-center gap-2">
        <LoaderCircle v-if="busy" class="size-4 animate-spin text-mute" aria-hidden="true" />
        <Button variant="outline" class="max-md:size-11 max-md:px-0" :disabled="busy || proto.status === 'running'" :aria-label="t('proto.header.start', { name: proto.name })" @click="actions.run(proto.name, 'start')">
          <Play class="fill-current" aria-hidden="true" />
          <span class="max-md:sr-only" aria-hidden="true">{{ t("activity.verbs.start") }}</span>
        </Button>
        <Button variant="outline" class="max-md:size-11 max-md:px-0" :disabled="busy || proto.status === 'stopped'" :aria-label="t('proto.header.stop', { name: proto.name })" @click="actions.run(proto.name, 'stop')">
          <Square class="fill-current" aria-hidden="true" />
          <span class="max-md:sr-only" aria-hidden="true">{{ t("activity.verbs.stop") }}</span>
        </Button>
        <Button variant="outline" class="max-md:size-11 max-md:px-0" :disabled="busy" :aria-label="t('proto.header.restart', { name: proto.name })" @click="actions.run(proto.name, 'restart')">
          <RotateCw aria-hidden="true" />
          <span class="max-md:sr-only" aria-hidden="true">{{ t("activity.verbs.restart") }}</span>
        </Button>
      </div>
    </div>

    <div class="flex flex-wrap gap-2">
      <Button
        v-for="preview in proto.previews"
        :key="preview.url"
        as="a"
        :href="preview.url"
        target="_blank"
        rel="noopener noreferrer"
        variant="secondary"
        size="sm"
        class="max-md:h-11"
      >
        <ArrowUpRight aria-hidden="true" />
        {{ hostOf(preview.url) }}
      </Button>
      <Button variant="outline" size="sm" class="max-md:h-11" :disabled="busy && proto.code_server !== 'running'" :title="t('protoRow.codeHint')" @click="openCode(proto)">
        <Code aria-hidden="true" />
        {{ t("proto.header.openCode") }}
      </Button>
      <Button
          v-if="proto.code_server === 'running'"
          variant="ghost"
          size="icon"
          class="max-md:size-11"
          :disabled="busy"
          :aria-label="t('protoRow.codeStop', { name: proto.name })"
          :title="t('protoRow.codeStop', { name: proto.name })"
          @click="actions.run(proto.name, 'code-server-stop')"
        >
          <CircleStop aria-hidden="true" />
        </Button>
      <Button v-if="proto.github" as="a" :href="proto.github" target="_blank" rel="noopener noreferrer" variant="outline" size="sm" class="max-md:h-11">
        <GitBranch aria-hidden="true" />
        {{ t("protoRow.github") }}
      </Button>
    </div>

    <ProtoTabs :proto="proto" />
  </header>
</template>
