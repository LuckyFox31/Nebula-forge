<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { ExternalLink } from "@lucide/vue";
import type { SourceSkill } from "../../../shared/skills";
import ReviewSection from "@/components/repositories/ReviewSection.vue";

// Section 07 of the review screen (spec #195): the Skills of the repository, in .claude/skills, and its CLAUDE.md, a link
// to read it on GitHub at the commit reviewed: what Claude follows in its session.
defineProps<{
  skills: SourceSkill[];
  claudeMd: { path: string; url: string } | null;
  locked?: boolean;
}>();

const { t } = useI18n();
</script>

<template>
  <ReviewSection :index="7" :title="t('repositories.sections.skills')" id="review-skills" :locked="locked">
    <p v-if="skills.length === 0" class="text-sm text-mute">{{ t("repositories.noSkills") }}</p>
    <div class="flex flex-wrap gap-3">
      <div v-for="skill in skills" :key="skill.path" class="flex min-w-0 flex-[1_1_240px] flex-col gap-1.5 rounded-[14px] bg-raise-2 p-3.5">
        <span class="font-mono text-sm break-all text-ink">{{ skill.name }}</span>
        <span v-if="skill.description" class="text-[13px] text-mute">{{ skill.description }}</span>
        <span v-if="skill.error" class="text-[13px] text-bad">{{ skill.error }}</span>
      </div>
      <a
        v-if="claudeMd"
        :href="claudeMd.url"
        target="_blank"
        rel="noopener noreferrer"
        class="flex min-w-0 flex-[1_1_240px] flex-col gap-1.5 rounded-[14px] bg-raise-2 p-3.5 no-underline hover:bg-nav-hover focus-visible:outline-2 focus-visible:outline-highlight"
      >
        <span class="font-mono text-sm break-all text-ink">{{ claudeMd.path }}</span>
        <span class="inline-flex items-center gap-1 text-[13px] text-link">{{ t("repositories.claudeMdRead") }}<ExternalLink class="size-3.5" aria-hidden="true" /></span>
      </a>
      <p v-else class="w-full text-sm text-mute">{{ t("repositories.noClaudeMd") }}</p>
    </div>
  </ReviewSection>
</template>
