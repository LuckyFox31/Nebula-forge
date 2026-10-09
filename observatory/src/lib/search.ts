// Searching and paging a long list in the browser, such as the plugins the marketplaces offer.

/** A text without case nor accents, to compare what was typed with what is shown. */
function fold(text: string): string {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

/** Whether each word of the query is in one of the fields; an empty query matches everything. */
export function matches(fields: (string | null | undefined)[], query: string): boolean {
  const words = fold(query).split(/\s+/).filter(Boolean);
  const haystack = fold(fields.filter((field): field is string => typeof field === "string").join("\n"));
  return words.every((word) => haystack.includes(word));
}

/** One page of a list. */
export interface Page<T> {
  items: T[];
  /** The page shown, from 1, brought back within the pages there are. */
  page: number;
  /** How many pages there are: at least one, even empty. */
  pages: number;
  total: number;
}

/** The page of the list at the given number, pages of the given size. */
export function paginate<T>(items: T[], page: number, size: number): Page<T> {
  const pages = Math.max(1, Math.ceil(items.length / size));
  const shown = Math.min(Math.max(1, page), pages);
  return { items: items.slice((shown - 1) * size, shown * size), page: shown, pages, total: items.length };
}
