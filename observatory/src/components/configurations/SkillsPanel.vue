<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ArrowUpCircle, CloudDownload, ExternalLink, GitCommitHorizontal, Info, RefreshCw, Trash2 } from "@lucide/vue";
import { GLOBAL_SKILLS } from "../../../shared/activity";
import { hasNewer, type InstalledSkill, skillUrl } from "../../../shared/skills";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import InstallSkills from "@/components/configurations/InstallSkills.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatMoment } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";
import { useSessionStore } from "@/stores/session";
import { useSkillsStore } from "@/stores/skills";

// The Skills of a level, with their source and the commit they are frozen at; install more from
// GitHub, check on demand whether their sources have a newer commit, update one or all those of a
// source, or remove one. An update that would lose changes made in place asks first, then overwrites;
// so does one refused because they were made since the list was read. A Skill installed outside of
// Nebula has no source: it can only be removed. Global: those every session sees, the Nursery and the
// Pulsars included. Of a Proto: in its repository, each committed or not, since the Pulsars see only
// what is pushed.
const props = defineProps<{
  /** The Proto of the Skills; null for the global ones. */
  proto: string | null;
}>();

const { t } = useI18n();
const skills = useSkillsStore();
const actions = useActionsStore();
const session = useSessionStore();
const busy = computed(() => actions.running(props.proto ?? GLOBAL_SKILLS));
const listed = computed(() => skills.skills(props.proto));
const loading = computed(() => skills.loading(props.proto));
const error = computed(() => skills.error(props.proto));
const checking = computed(() => skills.checking(props.proto));
const removing = ref(false);
const chosen = ref<InstalledSkill | null>(null);
const overwriting = ref(false);
// What the overwrite confirms: a Skill (name), or every Skill of a source; names are those modified in place.
const pending = ref<{ name?: string; source?: string; names: string[] }>({ names: [] });

/** The sources with a newer commit, each with how many of its Skills it would update. */
const newerSources = computed(() => {
  const counts = new Map<string, number>();
  for (const skill of listed.value ?? []) {
    if (skill.source && hasNewer(skill)) counts.set(skill.source, (counts.get(skill.source) ?? 0) + 1);
  }
  return [...counts].map(([source, count]) => ({ source, count }));
});

/** Whether a Skill can be updated: Nebula knows its source, and its folder is there. */
function updatable(skill: InstalledSkill): boolean {
  return skill.source !== null && skill.status !== "missing";
}

/** The Skills of the update modified in place, as the list last read them. */
function modifiedNames(name?: string, source?: string): string[] {
  return (listed.value ?? [])
    .filter((skill) => skill.status === "modified" && (source !== undefined ? skill.source === source : skill.name === name))
    .map((skill) => skill.name);
}

function askOverwrite(name?: string, source?: string) {
  pending.value = { name, source, names: modifiedNames(name, source) };
  overwriting.value = true;
}

/** Updates a Skill, or all those of a source; asks first when one was modified in place, even since the list was read. */
async function update(name?: string, source?: string) {
  if (modifiedNames(name, source).length) return askOverwrite(name, source);
  const outcome = await skills.update(props.proto, source !== undefined ? { source } : { name: name! }, false);
  if (outcome === "modified") askOverwrite(name, source);
}

async function overwrite() {
  const { name, source } = pending.value;
  const outcome = await skills.update(props.proto, source !== undefined ? { source } : { name: name! }, true);
  if (outcome === "succeeded") overwriting.value = false;
}

function askRemove(skill: InstalledSkill) {
  chosen.value = skill;
  removing.value = true;
}

async function remove() {
  if (chosen.value && (await skills.remove(props.proto, chosen.value.name))) removing.value = false;
}

function load() {
  void skills.load(props.proto);
  // On a Proto, the global Skills too: the installation refuses their names.
  if (props.proto !== null) void skills.load(null);
}

onMounted(load);
</script>

<template>
  <div class="grid gap-4">
    <div class="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm" role="note">
      <Info class="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
      <p>{{ t(proto === null ? "skills.everywhere" : "skills.onProto") }}</p>
    </div>

    <InstallSkills :proto="proto" />

    <Card class="gap-2 py-4 card-elevated">
      <CardHeader class="flex flex-wrap items-start justify-between gap-2">
        <div class="grid gap-1">
          <CardTitle>{{ proto === null ? t("skills.installedTitle") : t("skills.protoInstalledTitle", { proto }) }}</CardTitle>
          <CardDescription>{{ t(proto === null ? "skills.installedDescription" : "skills.protoInstalledDescription") }}</CardDescription>
        </div>
        <div class="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" :disabled="loading" :title="t('skills.checkHint')" @click="skills.check(proto)">
            <CloudDownload />
            {{ t("skills.check") }}
          </Button>
          <Button variant="outline" size="sm" :disabled="loading" @click="load">
            <RefreshCw :class="{ 'animate-spin': loading }" />
            {{ t("common.refresh") }}
          </Button>
        </div>
      </CardHeader>
      <CardContent class="grid gap-3 px-2">
        <p v-if="error" class="px-4 text-sm text-destructive" role="alert">{{ error }}</p>
        <div v-if="newerSources.length" class="mx-2 grid gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3" role="status">
          <div>
            <p class="text-sm font-medium">{{ t("skills.newerTitle") }}</p>
            <p class="text-xs text-muted-foreground">{{ t("skills.newerDescription") }}</p>
          </div>
          <div v-for="{ source, count } in newerSources" :key="source" class="flex flex-wrap items-center justify-between gap-2">
            <p class="min-w-0 text-sm">
              <span class="font-mono wrap-anywhere">{{ source }}</span>
              <span class="text-muted-foreground"> · {{ t("skills.newerSource", { n: count }, count) }}</span>
            </p>
            <Button size="sm" :disabled="busy" @click="update(undefined, source)">
              <ArrowUpCircle />
              {{ t("skills.updateAll") }}
            </Button>
          </div>
        </div>
        <div v-if="listed === null && !error" class="grid gap-2 px-4">
          <Skeleton v-for="index in 3" :key="index" class="h-9 w-full" />
        </div>
        <div v-else-if="listed?.length === 0" class="grid justify-items-center gap-2 py-8 text-center">
          <component :is="ICONS.skill" class="size-8 text-muted-foreground" aria-hidden="true" />
          <p class="max-w-md text-sm text-muted-foreground">{{ t(proto === null ? "skills.empty" : "skills.protoEmpty") }}</p>
        </div>
        <Table v-else-if="listed">
          <TableHeader>
            <TableRow>
              <TableHead>{{ t("skills.name") }}</TableHead>
              <TableHead>{{ t("skills.status") }}</TableHead>
              <TableHead class="hidden md:table-cell">{{ t("skills.source") }}</TableHead>
              <TableHead class="hidden xl:table-cell">{{ t("skills.installedAt") }}</TableHead>
              <TableHead class="w-12 md:w-20"><span class="sr-only">{{ t("common.actions") }}</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow v-for="skill in listed" :key="skill.name">
              <TableCell class="max-w-56 min-w-40 whitespace-normal sm:max-w-md">
                <p class="font-mono text-sm font-medium wrap-anywhere">{{ skill.name }}</p>
                <p v-if="skill.description" class="line-clamp-2 text-xs text-muted-foreground">{{ skill.description }}</p>
                <!-- On a phone, its source goes under its name: the row fits the screen. -->
                <p v-if="skill.source" class="mt-1 font-mono text-[11px] text-muted-foreground md:hidden">{{ skill.source }} · {{ skill.commit?.slice(0, 7) }}</p>
                <div class="mt-1 flex flex-wrap gap-1 empty:hidden">
                  <!-- Of a Proto: the Pulsars see only what is committed and pushed (ADR 0018). -->
                  <Badge
                    v-if="skill.committed !== null && skill.status !== 'missing'"
                    variant="outline"
                    class="h-auto gap-1 font-normal whitespace-normal"
                    :class="skill.committed ? 'text-muted-foreground' : 'border-warning/40 text-warning'"
                    :title="t(skill.committed ? 'skills.committedHint' : 'skills.notCommittedHint')"
                  >
                    <GitCommitHorizontal aria-hidden="true" />
                    {{ t(skill.committed ? "skills.committed" : "skills.notCommitted") }}
                  </Badge>
                  <!-- Once checked: whether its source has a newer commit, or cannot be read. -->
                  <Badge
                    v-if="hasNewer(skill)"
                    variant="outline"
                    class="h-auto gap-1 border-primary/40 font-normal whitespace-normal text-primary"
                    :title="t('skills.newerHint', { commit: skill.latest!.slice(0, 7) })"
                  >
                    <ArrowUpCircle aria-hidden="true" />
                    {{ t("skills.newer") }} · <span class="font-mono">{{ skill.latest!.slice(0, 7) }}</span>
                  </Badge>
                  <Badge v-else-if="checking && skill.latest" variant="outline" class="h-auto font-normal text-muted-foreground">
                    {{ t("skills.upToDate") }}
                  </Badge>
                </div>
                <p v-if="skill.latest_error" class="mt-1 text-xs wrap-anywhere text-destructive">{{ t("skills.checkFailed", { error: skill.latest_error }) }}</p>
              </TableCell>
              <TableCell class="align-top md:align-middle">
                <StateBadge :state="skill.status" :label="t(`skills.statuses.${skill.status}`)" :title="t(`skills.statusHints.${skill.status}`)" />
              </TableCell>
              <TableCell class="hidden md:table-cell">
                <a
                  v-if="skillUrl(skill)"
                  :href="skillUrl(skill)!"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="inline-flex items-center gap-1 font-mono text-xs text-muted-foreground hover:text-foreground hover:underline"
                >
                  {{ skill.source }} · {{ skill.commit?.slice(0, 7) }}
                  <ExternalLink class="size-3" aria-hidden="true" />
                </a>
                <span v-else class="text-xs text-muted-foreground">{{ t("skills.outsideNebula") }}</span>
              </TableCell>
              <TableCell class="hidden text-xs text-muted-foreground tabular-nums xl:table-cell">
                {{ skill.installed ? formatMoment(skill.installed, session.timezone ?? undefined) : "—" }}
              </TableCell>
              <TableCell class="align-top md:align-middle">
                <!-- Stacked on a phone: the row fits the screen. -->
                <div class="flex flex-col items-end gap-1 md:flex-row md:justify-end">
                  <Button
                    v-if="updatable(skill)"
                    :variant="hasNewer(skill) ? 'secondary' : 'ghost'"
                    size="icon-sm"
                    :class="hasNewer(skill) ? 'text-primary' : ''"
                    :disabled="busy"
                    :aria-label="t('skills.updateOne', { name: skill.name })"
                    :title="t('skills.update')"
                    @click="update(skill.name)"
                  >
                    <ArrowUpCircle />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    class="text-destructive hover:text-destructive"
                    :disabled="busy"
                    :aria-label="t('skills.removeOne', { name: skill.name })"
                    @click="askRemove(skill)"
                  >
                    <Trash2 />
                  </Button>
                </div>
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </CardContent>
    </Card>

    <ConfirmDialog
      v-model:open="removing"
      destructive
      :title="t('skills.removeTitle', { name: chosen?.name ?? '' })"
      :description="proto === null ? t(chosen?.source ? 'skills.removeDescription' : 'skills.removeUnmanaged') : t(chosen?.source ? 'skills.removeProtoDescription' : 'skills.removeProtoUnmanaged', { proto })"
      :confirm="t('skills.remove')"
      :busy="busy"
      @confirm="remove"
    >
      <template #icon><Trash2 /></template>
    </ConfirmDialog>

    <ConfirmDialog
      v-model:open="overwriting"
      destructive
      :title="pending.source !== undefined ? t('skills.overwriteSourceTitle', { source: pending.source }) : t('skills.overwriteTitle', { name: pending.name ?? '' })"
      :description="pending.source !== undefined ? t('skills.overwriteSourceDescription', { names: pending.names.join(', ') }) : t('skills.overwriteDescription', { name: pending.name ?? '' })"
      :confirm="t('skills.overwrite')"
      :busy="busy"
      @confirm="overwrite"
    >
      <template #icon><ArrowUpCircle /></template>
    </ConfirmDialog>
  </div>
</template>
