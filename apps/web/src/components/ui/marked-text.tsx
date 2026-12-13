import type { ReactNode } from 'react';

import { findNormalizedMatches, normalizeSearchText } from '@/lib/utils';

export interface MarkedTextProps {
  /** Plain text, shown as it is. */
  text: string;
  /** The words searched, as typed; blank marks nothing. */
  query: string;
}

/**
 * Text with every occurrence of the words searched wrapped in `<mark>`.
 *
 * Rendered as React children, never through `dangerouslySetInnerHTML`: the query
 * comes from the person, so the safest form is the one where it is never turned into
 * markup at all. Locating the matches is delegated to `findNormalizedMatches`, the
 * accent- and apostrophe-aware matcher the rest of the search stack uses, so the mark
 * lands on the ORIGINAL characters — typing "theme" marks "Thème".
 */
export function MarkedText({ text, query }: MarkedTextProps) {
  const ranges = findNormalizedMatches(text, normalizeSearchText(query.trim()));
  if (ranges.length === 0) return <>{text}</>;

  const parts: ReactNode[] = [];
  let cursor = 0;
  ranges.forEach((range, index) => {
    if (range.start > cursor) parts.push(text.slice(cursor, range.start));
    // A mark is a ground of its own, so its words take the foreground colour rather
    // than inheriting their line's: inherited, a muted line's grey measured 3.91:1
    // (light) and 4.21:1 (dark) on the tint, under the 4.5:1 floor (axe, 2026-12-12).
    parts.push(
      <mark key={index} className="rounded bg-primary/20 px-0.5 text-foreground">
        {text.slice(range.start, range.end)}
      </mark>
    );
    cursor = range.end;
  });
  if (cursor < text.length) parts.push(text.slice(cursor));
  return <>{parts}</>;
}
