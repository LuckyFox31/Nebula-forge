// The lines of the logs a page keeps and shows: no Vue here, the tests read it as is.

/** The most lines a page keeps: the oldest go first, so that a chatty service never fills the phone. */
export const KEPT_LINES = 5000;

/** The lines with the added ones at their end, the last KEPT_LINES only. */
export function appendLines(lines: readonly string[], added: readonly string[], kept = KEPT_LINES): string[] {
  const all = [...lines, ...added];
  return all.length > kept ? all.slice(all.length - kept) : all;
}

/** The lines that hold the filter, whatever their case; all of them for an empty filter. */
export function filterLines(lines: readonly string[], filter: string): readonly string[] {
  const needle = filter.trim().toLowerCase();
  return needle ? lines.filter((line) => line.toLowerCase().includes(needle)) : lines;
}
