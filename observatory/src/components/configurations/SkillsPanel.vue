<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ArrowUpCircle, LoaderCircle, Trash2 } from "@lucide/vue";
import { GLOBAL_SKILLS } from "../../../shared/activity";
import { hasNewer, type InstalledSkill, type SkillStatus, skillUrl } from "../../../shared/skills";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import InstallSkills from "@/components/configurations/InstallSkills.vue";
import TabColumns from "@/components/proto-page/TabColumns.vue";
import TabSection from "@/components/proto-page/TabSection.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { newerSources } from "@/lib/configurations";
import { formatMoment } from "@/lib/format";
import { useActionsStore } from "@/stores/actions";
import { useSessionStore } from "@/stores/session";
import { useSkillsStore } from "@/stores/skills";

// The Skills of a level (spec #195, mockup Config and Proto-skills): the list on the left, each with its
// status, its source and the commit it is frozen at; the form that installs more from GitHub on the
// right. Checking the sources is asked for ("Check for updates"), never done by a timer: a source with a
// newer commit then shows above the list, with the update of all its Skills in one click, and each of
// them a NEWER chip and its own Update. An update that would lose changes made in place asks first, then
// overwrites; so does one refused because they were made since the list was read. A Skill installed
// outside of Nebula has no source: it can only be removed. Global: those every session sees, the Nursery
// and the Pulsars included. Of a Proto: in its repository, each committed or not, since the Pulsars see
// only what is pushed; the global ones reach its session too.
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
const globalCount = computed(() => skills.skills(null)?.length ?? null);
const removing = ref(false);
const chosen = ref<InstalledSkill | null>(null);
const overwriting = ref(false);
// What the overwrite confirms: a Skill (name), or every Skill of a source; names are those modified in place.
const pending = ref<{ name?: string; source?: string; names: string[] }>({ names: [] });

const newer = computed(() => newerSources(listed.value ?? []));

/** The chip of each status, in the colours of the mockup. */
const STATUS_VARIANT: Record<SkillStatus, "ok" | "warn" | "destructive" | "outline"> = {
  tracked: "ok",
  modified: "warn",
  missing: "destructive",
  unmanaged: "outline",
};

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

/** Where a Skill comes from, as the mockup writes it: owner/repository @ commit. */
function origin(skill: InstalledSkill): string {
  return skill.source ? `${skill.source} @ ${skill.commit?.slice(0, 7) ?? "?"}` : t("skills.outsideNebula");
}

function load() {
  void skills.load(props.proto);
  // On a Proto, the global Skills too: the installation refuses their names, and the note counts them.
  if (props.proto !== null) void skills.load(null);
}

onMounted(load);
</script>

<template>
  <TabColumns>
    <div
      v-for="{ source, latest, count } in newer"
      :key="source"
      class="flex flex-wrap items-center gap-3 rounded-[14px] bg-highlight-soft px-4 py-3.5 shadow-[inset_0_0_0_1px_var(--highlight)]"
      role="status"
    >
      <span class="flex min-w-0 flex-[1_1_320px] flex-col gap-1">
        <span class="text-sm font-semibold">{{ t("skills.newerTitle") }}</span>
        <span class="text-[13px] text-mute">{{ t("skills.newerSourceText", { source, commit: latest.slice(0, 7), n: count }, count) }}</span>
      </span>
      <Button class="max-md:h-11" :disabled="busy" @click="update(undefined, source)">
        <LoaderCircle v-if="busy" class="animate-spin" />
        {{ t("skills.updateCount", { n: count }, count) }}
      </Button>
    </div>

    <TabSection :id="`skills-${proto ?? 'global'}`" :title="proto === null ? t('skills.installedTitle') : t('skills.protoInstalledTitle', { proto })">
      <template #meta><span class="normal-case tracking-normal">{{ proto === null ? "~/.claude/skills" : ".claude/skills" }}</span></template>
      <template #action>
        <Button variant="outline" size="sm" class="max-md:h-11" :disabled="loading" :title="t('skills.checkHint')" @click="skills.check(proto)">
          <LoaderCircle v-if="loading && checking" class="animate-spin" />
          {{ t("skills.check") }}
        </Button>
      </template>

      <p v-if="error" class="m-0 text-sm text-bad" role="alert">{{ error }}</p>
      <div v-if="listed === null && !error" class="flex flex-col gap-2">
        <Skeleton v-for="index in 3" :key="index" class="h-14 w-full" />
      </div>
      <p v-else-if="listed?.length === 0" class="m-0 border-y border-line py-4 text-sm text-mute">
        {{ t(proto === null ? "skills.empty" : "skills.protoEmpty") }}
      </p>
      <ul v-else-if="listed" class="m-0 list-none border-b border-line p-0">
        <li v-for="skill in listed" :key="skill.name" class="flex min-h-15 flex-wrap items-center gap-x-4 gap-y-3 border-t border-line py-2.5">
          <span class="flex min-w-0 flex-[1_1_280px] flex-col gap-1.5">
            <span class="flex flex-wrap items-center gap-2">
              <span class="font-display text-[15px] leading-none font-semibold wrap-anywhere">{{ skill.name }}</span>
              <Badge :variant="STATUS_VARIANT[skill.status]" :title="t(`skills.statusHints.${skill.status}`)">{{ t(`skills.statuses.${skill.status}`) }}</Badge>
              <Badge v-if="hasNewer(skill)" variant="highlight" :title="t('skills.newerHint', { commit: skill.latest!.slice(0, 7) })">{{ t("skills.newer") }}</Badge>
              <Badge v-else-if="checking && skill.latest" variant="outline">{{ t("skills.upToDate") }}</Badge>
              <!-- Of a Proto: the Pulsars see only what is committed and pushed (ADR 0018). -->
              <Badge
                v-if="skill.committed !== null && skill.status !== 'missing'"
                :variant="skill.committed ? 'outline' : 'warn'"
                :title="t(skill.committed ? 'skills.committedHint' : 'skills.notCommittedHint')"
              >
                {{ t(skill.committed ? "skills.committed" : "skills.notCommittedShort") }}
              </Badge>
            </span>
            <span v-if="skill.description" class="line-clamp-2 text-[13px] text-mute">{{ skill.description }}</span>
            <span v-if="skill.latest_error" class="text-xs wrap-anywhere text-bad">{{ t("skills.checkFailed", { error: skill.latest_error }) }}</span>
          </span>
          <a
            v-if="skillUrl(skill)"
            :href="skillUrl(skill)!"
            target="_blank"
            rel="noopener noreferrer"
            class="font-mono text-xs text-faint no-underline wrap-anywhere hover:text-ink hover:underline md:min-w-[210px]"
            :title="skill.installed ? t('skills.installedOn', { at: formatMoment(skill.installed, session.timezone ?? undefined) }) : undefined"
          >
            {{ origin(skill) }}
          </a>
          <span v-else class="font-mono text-xs text-faint md:min-w-[210px]">{{ origin(skill) }}</span>
          <span class="flex items-center gap-1 max-md:ml-auto">
            <Button
              v-if="hasNewer(skill) && skill.status !== 'missing'"
              variant="outline"
              size="sm"
              class="h-8 max-md:h-11"
              :disabled="busy"
              :aria-label="t('skills.updateOne', { name: skill.name })"
              @click="update(skill.name)"
            >
              <ArrowUpCircle />
              {{ t("skills.update") }}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              class="max-md:size-11"
              :disabled="busy"
              :aria-label="t('skills.removeOne', { name: skill.name })"
              @click="askRemove(skill)"
            >
              <Trash2 />
            </Button>
          </span>
        </li>
      </ul>
      <p v-if="proto !== null" class="m-0 rounded-xl bg-raise-2 px-3.5 py-3 text-[13px] text-mute">
        {{ t("skills.globalReach", { n: globalCount ?? 0 }, globalCount ?? 0) }}
      </p>
    </TabSection>

    <template #aside>
      <InstallSkills :proto="proto" />
    </template>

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
  </TabColumns>
</template>
