/**
 * Excerpt builder for the history-search results list (QW-2).
 *
 * Server results are raw message content (markdown / assistant HTML). The
 * results panel shows a short, plain-text window around the FIRST word found,
 * with the place of every searched word in it, so the caller renders each as a
 * React `<mark>` element — no HTML injection anywhere.
 */

import { MARKDOWN_SPAN_MAX_CHARS } from '@/lib/markdown-references';
import { findWordMatches, foldedSearchWords } from '@/lib/utils';

export interface SearchExcerpt {
  /** The window as plain text, an ellipsis on each side that was cut. */
  text: string;
  /** Where the searched words stand in `text`, in order; `end` is excluded. */
  marks: Array<{ start: number; end: number }>;
}

/** Ellipsis used on elided sides. */
const ELLIPSIS = '…';

/** The marks that open a Markdown heading line. */
const HEADING_MARK = /^[ \t]{0,3}#{1,6}[ \t]+/gm;
/** A tag, read to its own end: a `<` that never closes is text, and costs one pass. */
const TAG = /<[^<>]*>/g;
/** The marks Markdown wraps words in: strong emphasis, inline code. */
const WRAPPING_MARKS = /\*\*|`/g;
/**
 * A Markdown link or image, read as the words it shows (group 1). Its label and its
 * target are bounded (ADR-326): unbounded, each « [ » that opens no link rescans the
 * text to its end. Neither holds a line break and the target holds no blank, so
 * brackets typed as text (`[beta] (soon)`, `a[0](x y)`) stay where they were typed.
 */
const LINK = new RegExp(
  `!?\\[([^\\[\\]\\n]{1,${MARKDOWN_SPAN_MAX_CHARS}})\\]\\([^()\\s]{0,${MARKDOWN_SPAN_MAX_CHARS}}\\)`,
  'g'
);

/**
 * A stored message without its marks, its blanks and its lines untouched.
 *
 * The chat's messages are assistant HTML or Markdown, and what the exchange
 * history kept of an answer is Markdown (ADR-417): tags and the marks that
 * wrap or open words are dropped, a link is read as its label, and a mark typed
 * as text (`#42`, `3 * 4`) stays. Every pattern reads the text once (ADR-326,
 * `flatteners-linear.test.ts`).
 */
function withoutMarks(content: string): string {
  return content
    .replace(HEADING_MARK, '')
    .replace(TAG, ' ')
    .replace(LINK, '$1')
    .replace(WRAPPING_MARKS, '');
}

/**
 * A stored message as one line of plain text: what a result shows of it.
 *
 * @param content - Raw message content (markdown/HTML allowed).
 * @returns Its words on one line.
 */
export function searchPlainText(content: string): string {
  return withoutMarks(content).replace(/\s+/g, ' ').trim();
}

/** A message without its marks, its blanks collapsed within each line. */
function markedOffLines(content: string): string {
  return withoutMarks(content)
    .replace(/[ \t]+/g, ' ')
    .replace(/ ?\n ?/g, '\n');
}

/**
 * A stored message as plain text that keeps its lines: what is read when it is
 * read whole. A paragraph break stays one blank line.
 *
 * @param content - Raw message content (markdown/HTML allowed).
 * @returns Its words, line by line.
 */
export function plainTextLines(content: string): string {
  return markedOffLines(content)
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

/**
 * A link a cut ended inside: in its target, its label whole (group 1), or in its
 * label (group 2). Bounded like `LINK`; the end of the piece is the end of the text.
 */
const LINK_CUT_AFTER = new RegExp(
  `!?\\[([^\\[\\]\\n]{1,${MARKDOWN_SPAN_MAX_CHARS}})\\]\\([^()\\s]{0,${MARKDOWN_SPAN_MAX_CHARS}}$` +
    `|!?\\[([^\\[\\]\\n]{0,${MARKDOWN_SPAN_MAX_CHARS}})$`
);
/** A link a cut started inside the label of: what is left of the label (group 1). */
const LINK_CUT_BEFORE = new RegExp(
  `^([^\\[\\]\\n]{0,${MARKDOWN_SPAN_MAX_CHARS}})\\]\\([^()\\s]{0,${MARKDOWN_SPAN_MAX_CHARS}}\\)`
);

/**
 * A line break a paragraph goes on after: the next line opens no list item. A card's
 * value under its label (`Name` then `: value`) and a sentence folded on two lines read
 * as one line; each item of a list keeps its own.
 */
const SOFT_BREAK = /\n(?![-*+] |\d{1,9}[.)] )/g;

/**
 * A PIECE of a stored message as plain text: what a list shows of a long text among
 * others. Each paragraph and each list item reads on one line and none is blank; a link
 * the cut fell inside — a long address is where a cut falls — is read as the words left
 * of it. Without a cut on a side, brackets at that edge are text the person typed, and
 * stay.
 *
 * @param content - A piece of raw message content (markdown/HTML allowed).
 * @param cut - Whether text was left out before the piece, and after it.
 * @returns Its words, a paragraph or a list item a line.
 */
export function plainTextPiece(content: string, cut: { before: boolean; after: boolean }): string {
  const from = cut.before ? content.replace(LINK_CUT_BEFORE, '$1') : content;
  const piece = cut.after ? from.replace(LINK_CUT_AFTER, '$1$2') : from;
  return markedOffLines(piece)
    .split(/\n{2,}/)
    .map(paragraph => paragraph.replace(SOFT_BREAK, ' '))
    .join('\n')
    .trim();
}

/**
 * Build a plain-text excerpt opening on the first word of `query` the message holds.
 *
 * The search reads every word in any order (ADR-417), so the words of a result are
 * rarely side by side: the window is placed on the first one found, and every
 * searched word it shows is located.
 *
 * @param content - Raw message content (markdown/HTML allowed).
 * @param query - Raw user search term.
 * @param radius - Max characters kept on each side of the first word found.
 * @returns The window and its marks, or null when no word of the query is in the
 *   plain-text form (e.g. it only matched markup that was stripped).
 */
export function buildSearchExcerpt(
  content: string,
  query: string,
  radius = 60
): SearchExcerpt | null {
  const plain = searchPlainText(content);
  const found = findWordMatches(plain, foldedSearchWords(query));
  if (found.length === 0) return null;

  const from = Math.max(0, found[0].start - radius);
  const to = Math.min(plain.length, found[0].end + radius);
  const lead = from > 0 ? ELLIPSIS : '';

  return {
    text: lead + plain.slice(from, to) + (to < plain.length ? ELLIPSIS : ''),
    // A word the cut runs through is left unmarked rather than marked in part.
    marks: found
      .filter(range => range.start >= from && range.end <= to)
      .map(range => ({
        start: range.start - from + lead.length,
        end: range.end - from + lead.length,
      })),
  };
}
