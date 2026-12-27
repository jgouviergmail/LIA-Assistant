import { clsx, type ClassValue } from 'clsx';
import { extendTailwindMerge, validators } from 'tailwind-merge';

/**
 * tailwind-merge taught the app's own `text-px-*` utility (globals.css): a px
 * font size that follows the reader's text scale. Unknown, `text-px-10` reads
 * as a text COLOUR, and `cn('text-px-10', 'text-cyan-800')` dropped the colour.
 *
 * And a gradient's former name, `bg-gradient-to-*`: Tailwind still draws it, but
 * the merger only knows `bg-linear-to-*` and read the other as a ground COLOUR,
 * so `cn('bg-card', 'bg-gradient-to-br …')` dropped the card's ground.
 */
const twMerge = extendTailwindMerge({
  extend: {
    classGroups: {
      'font-size': [{ 'text-px': [validators.isInteger] }],
      'bg-image': [{ 'bg-gradient-to': ['t', 'tr', 'r', 'br', 'b', 'bl', 'l', 'tl'] }],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Google image domains that need proxying for COEP: require-corp compatibility.
 */
export const GOOGLE_IMAGE_DOMAINS = [
  'lh3.googleusercontent.com',
  'lh4.googleusercontent.com',
  'lh5.googleusercontent.com',
  'lh6.googleusercontent.com',
];

/**
 * Convert a Google image URL to use our proxy endpoint.
 * This is needed for COEP: require-corp compatibility on Safari iOS.
 *
 * Google's lh3.googleusercontent.com doesn't send CORS headers,
 * so we proxy the image through our backend.
 *
 * @param url - Original image URL
 * @returns Proxied URL if it's a Google image, original URL otherwise
 */
export function proxyGoogleImageUrl(url: string | null | undefined): string | null {
  if (!url) return null;

  try {
    const parsed = new URL(url);
    if (GOOGLE_IMAGE_DOMAINS.includes(parsed.hostname)) {
      // Use the auth proxy endpoint
      return `/api/v1/auth/profile-image-proxy?url=${encodeURIComponent(url)}`;
    }
  } catch {
    // Invalid URL, return as-is
  }

  return url;
}

/**
 * Generate a UUID that works in both secure (HTTPS) and insecure (HTTP) contexts.
 * crypto.randomUUID() only works in secure contexts (HTTPS or localhost).
 * This fallback uses crypto.getRandomValues() which works everywhere.
 */
export function generateUUID(): string {
  // Use native crypto.randomUUID if available (secure context)
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }

  // Fallback for insecure contexts (HTTP on non-localhost)
  // Uses crypto.getRandomValues() which is available in all modern browsers
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
    const r = (crypto.getRandomValues(new Uint8Array(1))[0] & 15) >> (c === 'x' ? 0 : 3);
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

/**
 * Typographic characters folded to the form a keyboard produces.
 *
 * Stripping diacritics is not enough: the translations mix the curly apostrophe
 * U+2019 with the ASCII one (measured 2026-07-28 across the six locales — 212
 * curly in `fr`, 94 in `it`, 16 in `en`), and French typography inserts no-break
 * spaces before double punctuation. A reader types `'` and a plain space, so
 * `settings.security.auth.description` — "application d’authentification" —
 * could not be found by searching "d'authentification".
 *
 * Every entry replaces ONE code point with ONE code point. That is a hard
 * constraint, not a coincidence: `findNormalizedMatches` maps normalized offsets
 * back to original ones by summing `normalizeSearchText(char).length`, so the
 * three highlighters built on it stay exact only while folding preserves length.
 * Ligature folding (`ß`→`ss`, `œ`→`oe`) is deliberately NOT done here for that
 * reason — it would need its own evidence and its own mapping proof.
 */
const SEARCH_FOLDINGS: ReadonlyArray<readonly [RegExp, string]> = [
  // Right/left single quotation mark, modifier letter apostrophe.
  [/[‘’ʼ]/g, "'"],
  // No-break space, narrow no-break space.
  [/[  ]/g, ' '],
];

/**
 * Normalize text for search: lowercase, strip accents, fold typography.
 * Useful for case-insensitive, accent-insensitive search.
 *
 * The single matcher of the whole search stack — FAQ, search excerpts, markdown
 * highlighting, chat history, slash commands and the settings search all go
 * through it, so any change here must keep one code point per code point.
 *
 * @param text - Text to normalize
 * @returns Normalized text (lowercase, no accents, keyboard-form punctuation)
 *
 * @example
 * normalizeSearchText('Café') // 'cafe'
 * normalizeSearchText('Gérard') // 'gerard'
 * normalizeSearchText('Ñoño') // 'nono'
 * normalizeSearchText('d’authentification') // "d'authentification"
 */
export function normalizeSearchText(text: string): string {
  const stripped = text
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, ''); // Remove diacritical marks
  return SEARCH_FOLDINGS.reduce(
    (folded, [pattern, replacement]) => folded.replace(pattern, replacement),
    stripped
  );
}

/**
 * Find every occurrence of an already-normalized query inside `text`,
 * returned as ORIGINAL-text index ranges (QW-2 history search).
 *
 * Matching happens on the `normalizeSearchText` form while the ranges map
 * back to the original characters \u2014 searching "reunion" locates the literal
 * "R\u00c9UNION". Plain `indexOf` matching: the query is never a pattern.
 *
 * @param text - Original text to scan.
 * @param normalizedQuery - Query already passed through `normalizeSearchText`.
 * @returns Non-overlapping `[start, end)` ranges into `text`, in order.
 */
export function findNormalizedMatches(
  text: string,
  normalizedQuery: string
): Array<{ start: number; end: number }> {
  if (!normalizedQuery) return [];
  const normalized = normalizeSearchText(text);
  if (!normalized.includes(normalizedQuery)) return [];
  return locateInFolded(text, normalized, [normalizedQuery]);
}

/**
 * Where each query stands in `text`, as ORIGINAL-text ranges: the text is folded by
 * the caller and mapped back ONCE, whatever the number of queries.
 *
 * @param text - Original text.
 * @param normalized - `normalizeSearchText(text)`.
 * @param queries - Already-normalized, non-empty queries the normalized text holds.
 * @returns The ranges of the first query in order, then those of the next.
 */
function locateInFolded(
  text: string,
  normalized: string,
  queries: readonly string[]
): Array<{ start: number; end: number }> {
  // Original char index \u2192 normalized index (\u00e9 contributes one normalized char,
  // combining marks contribute zero). Same mapping the FAQ highlighter uses.
  const map: number[] = [];
  let normalizedPos = 0;
  for (let i = 0; i < text.length; i++) {
    map.push(normalizedPos);
    normalizedPos += normalizeSearchText(text[i]).length;
  }
  map.push(normalizedPos); // end sentinel

  // The map never decreases, so each bound is found by bisection: a text holding
  // thousands of matches is still read in one pass, not once per match.
  const firstIndex = (holds: (index: number) => boolean): number => {
    let low = 0;
    let high = text.length;
    while (low < high) {
      const middle = (low + high) >>> 1;
      if (holds(middle)) high = middle;
      else low = middle + 1;
    }
    return low;
  };
  const toOriginalStart = (ns: number): number => firstIndex(i => map[i + 1] > ns);
  const toOriginalEnd = (ne: number): number => firstIndex(i => map[i] >= ne);

  const ranges: Array<{ start: number; end: number }> = [];
  for (const query of queries) {
    let searchFrom = 0;
    for (;;) {
      const ns = normalized.indexOf(query, searchFrom);
      if (ns === -1) break;
      const ne = ns + query.length;
      ranges.push({ start: toOriginalStart(ns), end: toOriginalEnd(ne) });
      searchFrom = ne;
    }
  }
  return ranges;
}

/**
 * The blanks a search is cut at: the characters the SERVER reads as whitespace
 * (Python's `str.split()`, `apps/api/src/core/sql_search.py`), written out so that
 * both splitters read the very same ones — `\s` disagrees on a few of them (it holds
 * the byte order mark, and neither the next-line sign nor the information separators).
 */
const SEARCH_BLANKS =
  '\\t-\\r\\u001c-\\u001f \\u0085\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000';
const SEARCH_BLANK_RUN = new RegExp(`[${SEARCH_BLANKS}]+`);
const SEARCH_OUTER_BLANKS = new RegExp(`^[${SEARCH_BLANKS}]+|[${SEARCH_BLANKS}]+$`, 'g');
/**
 * What surrounds a word and says nothing of it — the server's own list
 * (`SEARCH_WORD_EDGES`). A sign or a unit INSIDE a word is the person's: `c++`,
 * `50%`, `rendez-vous` and `aujourd'hui` are read whole.
 */
const SEARCH_WORD_EDGES = '.,;:!?¿¡…"\'“”„«»()[]{}‘’。、，；：！？';
/**
 * What makes a word of a chunk: one letter or digit. A sign standing alone between
 * two words (a dash, « & », a bullet) is not one, or « devis - toiture » would ask
 * every message for a dash — and mark every dash on the page.
 */
const SEARCH_WORD_SIGN = /[\p{L}\p{N}]/u;

/** A chunk of a search without the punctuation around it. */
function withoutEdges(chunk: string): string {
  let start = 0;
  let end = chunk.length;
  while (start < end && SEARCH_WORD_EDGES.includes(chunk[start])) start += 1;
  while (end > start && SEARCH_WORD_EDGES.includes(chunk[end - 1])) end -= 1;
  return chunk.slice(start, end);
}

/**
 * The words of a search over what was said or remembered (ADR-417): the runs of
 * characters between blanks, the punctuation around each set aside, each word once,
 * a word holding at least one letter or digit. The server finds a text when EVERY
 * one of them is in it, in any order; this is its splitter's twin, held equal by one
 * table of cases (`__tests__/search-words.cases.json`), so the page marks what the
 * server found.
 *
 * A search holding no word at all is read as it stands, as one needle.
 *
 * @param query - What the person typed.
 * @returns The words, in the order typed; none for a blank search.
 */
export function searchWords(query: string): string[] {
  const words: string[] = [];
  for (const chunk of query.split(SEARCH_BLANK_RUN)) {
    const word = withoutEdges(chunk);
    if (SEARCH_WORD_SIGN.test(word) && !words.includes(word)) words.push(word);
  }
  if (words.length > 0) return words;
  const whole = query.replace(SEARCH_OUTER_BLANKS, '');
  return whole === '' ? [] : [whole];
}

/**
 * The words of a search, folded as texts are compared (`normalizeSearchText`), each
 * once: what a caller reads many texts against.
 *
 * @param query - What the person typed.
 * @returns The folded words; none for a blank search.
 */
export function foldedSearchWords(query: string): string[] {
  return Array.from(new Set(searchWords(query).map(normalizeSearchText)));
}

/**
 * Every occurrence of every word of a search inside `text`, as ORIGINAL-text ranges:
 * what a highlighter marks when the search is read word by word.
 *
 * @param text - Original text to scan.
 * @param foldedWords - The search's words (`foldedSearchWords`).
 * @returns `[start, end)` ranges into `text`, in order, none over another: where two
 *   words overlap or touch, one range covers both.
 */
export function findWordMatches(
  text: string,
  foldedWords: readonly string[]
): Array<{ start: number; end: number }> {
  // Folded once, whatever the number of words: a highlighter reads every text node
  // of every message shown against the same words.
  const normalized = normalizeSearchText(text);
  const held = foldedWords.filter(word => word !== '' && normalized.includes(word));
  if (held.length === 0) return [];
  const found = locateInFolded(text, normalized, held);
  found.sort((a, b) => a.start - b.start || a.end - b.end);
  const merged: Array<{ start: number; end: number }> = [];
  for (const range of found) {
    const last = merged[merged.length - 1];
    if (last && range.start <= last.end) last.end = Math.max(last.end, range.end);
    else merged.push({ ...range });
  }
  return merged;
}
