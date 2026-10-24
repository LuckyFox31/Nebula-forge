<script setup lang="ts">
// A list of rows of Equinox (ListRow): no frame, a rule between the rows and one under the last.
// A list by default (ul, with its role kept even without bullets, which Safari would drop); as="div"
// when the rows are links (ListRow as a RouterLink) or anything that is not a list item.
withDefaults(defineProps<{ as?: string }>(), { as: "ul" });
</script>

<template>
  <component :is="as" :role="as === 'ul' || as === 'ol' ? 'list' : undefined" class="m-0 list-none border-b border-line p-0">
    <slot />
  </component>
</template>
