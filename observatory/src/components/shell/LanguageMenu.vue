<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { Languages } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { LOCALE_NAMES, LOCALES, type Locale, setLocale } from "@/i18n";

const { t, locale } = useI18n();
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger as-child>
      <Button variant="ghost" size="sm" :aria-label="t('language.label')" class="gap-1.5 px-2">
        <Languages />
        <span class="text-xs font-medium uppercase">{{ locale }}</span>
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end">
      <DropdownMenuLabel>{{ t("language.label") }}</DropdownMenuLabel>
      <DropdownMenuRadioGroup :model-value="locale" @update:model-value="(value) => setLocale(value as Locale)">
        <DropdownMenuRadioItem v-for="code in LOCALES" :key="code" :value="code" :lang="code">
          {{ LOCALE_NAMES[code] }}
        </DropdownMenuRadioItem>
      </DropdownMenuRadioGroup>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
