import { onUnmounted, ref, toValue, watchEffect, type MaybeRefOrGetter } from "vue";

// What the head of the page says after where the page is (Overview · Friday 23 October · 21:42, in the
// mockup): a page gives it with usePageContext while it is shown; the shell writes it after the path of
// the page, on a computer. Nothing by default.

/** The context of the page shown, read by the head of the page (PageTop). */
export const pageContext = ref("");

/** Writes a text after the path of the page in its head, for as long as the page is shown. */
export function usePageContext(text: MaybeRefOrGetter<string>) {
  watchEffect(() => (pageContext.value = toValue(text)));
  onUnmounted(() => (pageContext.value = ""));
}
