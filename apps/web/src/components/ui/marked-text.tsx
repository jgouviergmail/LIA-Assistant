import type { ReactNode } from 'react';

import {
  findNormalizedMatches,
  findWordMatches,
  foldedSearchWords,
  normalizeSearchText,
} from '@/lib/utils';

export interface MarkedRangesProps {
  /** Plain text, shown as it is. */
  text: string;
  /** The parts to mark, in the text's order, none over another; `end` is excluded. */
  ranges: readonly { start: number; end: number }[];
  /**
   * The mark's own look, for a surface whose stylesheet draws its marks (the chat's
   * `lia-search-mark`); the tinted mark of the settings otherwise.
   */
  markClassName?: string;
}

/**
 * Text with the parts a search found wrapped in `<mark>`, for a search that locates
 * them itself; `MarkedText` finds the words typed.
 *
 * Rendered as React children, never through `dangerouslySetInnerHTML`: the query
 * comes from the person, so the safest form is the one where it is never turned into
 * markup at all.
 */
export function MarkedRanges({ text, ranges, markClassName }: MarkedRangesProps) {
  if (ranges.length === 0) return <>{text}</>;

  const parts: ReactNode[] = [];
  let cursor = 0;
  ranges.forEach((range, index) => {
    if (range.start > cursor) parts.push(text.slice(cursor, range.start));
    // A mark is a ground of its own, so its words take the foreground colour rather
    // than inheriting their line's: inherited, a muted line's grey measured 3.91:1
    // (light) and 4.21:1 (dark) on the tint, under the 4.5:1 floor (axe, 2026-12-12).
    parts.push(
      <mark key={index} className={markClassName ?? 'rounded bg-primary/20 px-0.5 text-foreground'}>
        {text.slice(range.start, range.end)}
      </mark>
    );
    cursor = range.end;
  });
  if (cursor < text.length) parts.push(text.slice(cursor));
  return <>{parts}</>;
}

export interface MarkedTextProps {
  /** Plain text, shown as it is. */
  text: string;
  /** The words searched, as typed; blank marks nothing. */
  query: string;
  /**
   * Mark every word of the search wherever it stands, for a search the server reads
   * word by word — what was said and remembered (ADR-417). Left out, the search is
   * marked as the one string it was typed as, which is how the lists filtered in the
   * page read it (the feed, the settings).
   */
  everyWord?: boolean;
}

/**
 * Text with every occurrence of the words searched wrapped in `<mark>`.
 *
 * Locating the matches is delegated to `findNormalizedMatches`, the accent- and
 * apostrophe-aware matcher the rest of the search stack uses, so the mark lands on
 * the ORIGINAL characters — typing "theme" marks "Thème".
 */
export function MarkedText({ text, query, everyWord = false }: MarkedTextProps) {
  const ranges = everyWord
    ? findWordMatches(text, foldedSearchWords(query))
    : findNormalizedMatches(text, normalizeSearchText(query.trim()));
  return <MarkedRanges text={text} ranges={ranges} />;
}
