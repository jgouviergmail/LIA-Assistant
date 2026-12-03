/**
 * What a fresh look changes of a page being read (owner, 2026-12-02).
 *
 * A hint says the feed changed. Two kinds of change hide behind it: a row that is on screen
 * became something else (its words were prepared, it was filed under categories), or the
 * list itself moved (an article arrived, another left). The first is shown at once, at the
 * row's own place: the reader is looking at it. The second is said, and applied only when
 * asked: a list never moves under its reader.
 *
 * Pure: no request, no state.
 */
import type { NewsPageData } from '@/types/news';

export interface SettledNewsPage {
  /** The page to show now. */
  page: NewsPageData;
  /** Whether the list itself changed: what is said to the reader, and applied when asked. */
  moved: boolean;
}

/**
 * @param shown - The page on screen.
 * @param fresh - The same request, read again.
 * @returns The fresh page whole when it holds the same rows in the same order; else the
 *   page on screen with each row it still holds as it now reads, and the list said moved.
 */
export function settleNewsPage(shown: NewsPageData, fresh: NewsPageData): SettledNewsPage {
  const same =
    shown.items.length === fresh.items.length &&
    shown.items.every((item, index) => item.id === fresh.items[index]?.id);
  if (same) return { page: fresh, moved: false };
  const byId = new Map(fresh.items.map(item => [item.id, item]));
  return {
    // Counts, snapshot and cursor stay those of the list on screen: it was not re-read.
    page: { ...shown, items: shown.items.map(item => byId.get(item.id) ?? item) },
    moved: true,
  };
}
