/**
 * How a notebook entry is reviewed (ADR-396): recognised among others while it is being
 * learned, written from memory once learned (its example's gap first, alternating with the bare
 * meaning), and a grammar point or a custom recalled as a card. Pure and deterministic: the same
 * entry is asked the same way, with the same options, every time it comes back.
 */
import type { NotebookEntry, ReviewMode } from '@/types/language';
import { normalize } from './answers';

/** Options a choice shows: the term and three others of its kind. */
const CHOICES = 4;
/** Below this many options, recognising is guessing: the entry becomes a card. */
const CHOICES_MIN = 3;
/** Languages whose words are not separated by spaces: a term is found as written. */
const UNSPACED: ReadonlySet<string> = new Set(['zh-CN']);

/** A sentence with a gap where the entry's words stand, and the words that fill it. */
export interface Cloze {
  before: string;
  answer: string;
  after: string;
}

/** FNV-1a: a stable order from an identity, never a random one. */
function hash(text: string): number {
  let value = 0x811c9dc5;
  for (const char of text) {
    value ^= char.codePointAt(0) ?? 0;
    value = Math.imul(value, 0x01000193) >>> 0;
  }
  return value;
}

function escaped(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function find(example: string, words: string, language: string): Cloze | null {
  if (!words.trim()) return null;
  const bounded = UNSPACED.has(language)
    ? escaped(words)
    : `(?<![\\p{L}\\p{N}])${escaped(words)}(?![\\p{L}\\p{N}])`;
  const match = new RegExp(bounded, 'iu').exec(example);
  if (!match) return null;
  return {
    before: example.slice(0, match.index),
    answer: match[0],
    after: example.slice(match.index + match[0].length),
  };
}

/**
 * The gap the entry's example leaves: the term as written, or, for a word, its head word (an
 * article or a particle precedes it in every practised language).
 *
 * @param entry - The notebook entry.
 * @returns The example cut around the words it holds, or null when it holds none.
 */
export function clozeOf(
  entry: Pick<NotebookEntry, 'term' | 'example' | 'kind' | 'language'>
): Cloze | null {
  const whole = find(entry.example, entry.term, entry.language);
  if (whole || entry.kind !== 'word' || UNSPACED.has(entry.language)) return whole;
  const head = entry.term.trim().split(/\s+/u).pop() ?? '';
  return head === entry.term.trim() ? null : find(entry.example, head, entry.language);
}

/**
 * The options of a choice: the term and up to three others of its kind from the queue, each
 * written once, in an order fixed by the entry.
 *
 * @param entry - The entry to recognise.
 * @param pool - The entries reviewed alongside it.
 * @returns The options, the term among them.
 */
export function choiceOptions(entry: NotebookEntry, pool: readonly NotebookEntry[]): string[] {
  const seen = new Set([normalize(entry.term)]);
  const others = pool
    .filter(other => other.kind === entry.kind && other.id !== entry.id)
    .sort((a, b) => hash(entry.id + a.id) - hash(entry.id + b.id))
    .filter(other => {
      const key = normalize(other.term);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .slice(0, CHOICES - 1)
    .map(other => other.term);
  return [entry.term, ...others].sort((a, b) => hash(entry.id + a) - hash(entry.id + b));
}

/**
 * How one entry of a review is asked.
 *
 * @param entry - The entry.
 * @param pool - The entries of the same review, for a choice's options.
 * @param index - The entry's place in the review: learned words alternate gap and meaning.
 * @returns The mode the review records.
 */
export function reviewMode(
  entry: NotebookEntry,
  pool: readonly NotebookEntry[],
  index: number
): ReviewMode {
  if (entry.kind === 'grammar' || entry.kind === 'culture') return 'flashcard';
  if (entry.status === 'new' || entry.status === 'learning')
    return choiceOptions(entry, pool).length >= CHOICES_MIN ? 'choice' : 'flashcard';
  return index % 2 === 0 && clozeOf(entry) ? 'cloze' : 'typing';
}
