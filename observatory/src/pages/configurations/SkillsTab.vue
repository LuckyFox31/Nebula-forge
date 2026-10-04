<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ExternalLink, Info, RefreshCw, Trash2 } from "@lucide/vue";
import { GLOBAL_SKILLS } from "../../../shared/activity";
import { type InstalledSkill, skillUrl } from "../../../shared/skills";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import InstallSkills from "@/components/configurations/InstallSkills.vue";
import StateBadge from "@/components/StateBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatMoment } from "@/lib/format";
import { ICONS } from "@/lib/icons";
import { useActionsStore } from "@/stores/actions";
import { useSessionStore } from "@/stores/session";
import { useSkillsStore } from "@/stores/skills";

// The global Skills: those every session sees, the Nursery and the Pulsars included, with their
// source and the commit they are frozen at; install more from GitHub, or remove one.
const { t } = useI18n();
const skills = useSkillsStore();
const actions = useActionsStore();
const session = useSessionStore();
const busy = computed(() => actions.running(GLOBAL_SKILLS));
const removing = ref(false);
const chosen = ref<InstalledSkill | null>(null);

function askRemove(skill: InstalledSkill) {
  chosen.value = skill;
  removing.value = true;
}

async function remove() {
  if (chosen.value && (await skills.remove(chosen.value.name))) removing.value = false;
}

onMounted(skills.load);
</script>

<template>
  <div class="grid gap-4">
    <div class="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm" role="note">
      <Info class="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
      <p>{{ t("skills.everywhere") }}</p>
    </div>

    <InstallSkills />

    <Card class="gap-2 py-4 card-elevated">
      <CardHeader class="flex flex-wrap items-start justify-between gap-2">
        <div class="grid gap-1">
          <CardTitle>{{ t("skills.installedTitle") }}</CardTitle>
          <CardDescription>{{ t("skills.installedDescription") }}</CardDescription>
        </div>
        <Button variant="outline" size="sm" :disabled="skills.loading" @click="skills.load">
          <RefreshCw :class="{ 'animate-spin': skills.loading }" />
          {{ t("common.refresh") }}
        </Button>
      </CardHeader>
      <CardContent class="px-2">
        <p v-if="skills.error" class="px-4 text-sm text-destructive" role="alert">{{ skills.error }}</p>
        <div v-if="skills.skills === null && !skills.error" class="grid gap-2 px-4">
          <Skeleton v-for="index in 3" :key="index" class="h-9 w-full" />
        </div>
        <div v-else-if="skills.skills?.length === 0" class="grid justify-items-center gap-2 py-8 text-center">
          <component :is="ICONS.skill" class="size-8 text-muted-foreground" aria-hidden="true" />
          <p class="max-w-md text-sm text-muted-foreground">{{ t("skills.empty") }}</p>
        </div>
        <Table v-else-if="skills.skills">
          <TableHeader>
            <TableRow>
              <TableHead>{{ t("skills.name") }}</TableHead>
              <TableHead>{{ t("skills.status") }}</TableHead>
              <TableHead class="hidden md:table-cell">{{ t("skills.source") }}</TableHead>
              <TableHead class="hidden lg:table-cell">{{ t("skills.installedAt") }}</TableHead>
              <TableHead class="w-12"><span class="sr-only">{{ t("common.actions") }}</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow v-for="skill in skills.skills" :key="skill.name">
              <TableCell class="max-w-56 whitespace-normal sm:max-w-md">
                <p class="font-mono text-sm font-medium wrap-anywhere">{{ skill.name }}</p>
                <p v-if="skill.description" class="line-clamp-2 text-xs text-muted-foreground">{{ skill.description }}</p>
                <!-- On a phone, its source goes under its name: the row fits the screen. -->
                <p v-if="skill.source" class="mt-1 font-mono text-[11px] text-muted-foreground md:hidden">{{ skill.source }} · {{ skill.commit?.slice(0, 7) }}</p>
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
              <TableCell class="hidden text-xs text-muted-foreground tabular-nums lg:table-cell">
                {{ skill.installed ? formatMoment(skill.installed, session.timezone ?? undefined) : "—" }}
              </TableCell>
              <TableCell class="text-right align-top md:align-middle">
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
      :description="t(chosen?.source ? 'skills.removeDescription' : 'skills.removeUnmanaged')"
      :confirm="t('skills.remove')"
      :busy="busy"
      @confirm="remove"
    >
      <template #icon><Trash2 /></template>
    </ConfirmDialog>
  </div>
</template>
