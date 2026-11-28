/**
 * How a typed answer is read in the browser: the twin of the server's `answers.py` (ADR-396),
 * held equal to it by the shared `__tests__/answer-vectors.json`, so a learner is graded the same
 * way whether the page or the server checks the answer.
 *
 * Lengths and distances count letters (code points), as Python's strings do, never UTF-16 units.
 */
import type { AnswerGrade } from '@/types/language';

/** The scheduler rating a grade stands for: an answer right but for its form is « Hard ». */
export const RATING_OF: Readonly<Record<AnswerGrade, 1 | 2 | 3>> = {
  exact: 3,
  close: 2,
  typo: 2,
  wrong: 1,
};

const APOSTROPHES = /[’‘ʼ`]/g;
const DASHES = /[‐‑–—]/g;
const PUNCTUATION = /[\p{P}\p{S}]/u;
/** Python's str.isspace: Unicode whitespace and the four information separators. */
const SPACE = /[\p{White_Space}\u001c-\u001f]/u;
const SPACES = /[\p{White_Space}\u001c-\u001f]+/u;
const COMBINING = /\p{Mn}/u;
/** Languages whose words are not spelled letter by letter: one wrong sign is another word. */
const NO_TYPO_LANGUAGES: ReadonlySet<string> = new Set(['zh-CN']);

function words(text: string): string {
  return text.split(SPACES).filter(Boolean).join(' ');
}

function trimmed(chars: string[]): string {
  const outer = (char: string) => PUNCTUATION.test(char) || SPACE.test(char);
  let start = 0;
  let end = chars.length;
  while (start < end && outer(chars[start])) start += 1;
  while (end > start && outer(chars[end - 1])) end -= 1;
  return chars.slice(start, end).join('');
}

/** The form an answer is compared in: case, spacing and outer punctuation dropped. */
export function normalize(text: string): string {
  const lowered = text.normalize('NFKC').replace(APOSTROPHES, "'").replace(DASHES, '-');
  return trimmed(Array.from(words(lowered.toLowerCase())));
}

/** The form an answer is ALMOST right in: no diacritic, no punctuation, ß as ss. */
export function fold(text: string): string {
  const decomposed = normalize(text).replace(/ß/g, 'ss').normalize('NFKD');
  const kept = Array.from(decomposed)
    .filter(char => !COMBINING.test(char))
    .map(char => (PUNCTUATION.test(char) ? ' ' : char))
    .join('');
  return words(kept);
}

/** Only the diagonal band that can still be a typo is visited; memory is bounded too. */
function distance(left: string, right: string, limit: number): number {
  const a = Array.from(left);
  const b = Array.from(right);
  const beyond = limit + 1;
  if (Math.abs(a.length - b.length) > limit) return beyond;
  let previous = new Map<number, number>();
  for (let column = 0; column <= Math.min(limit, b.length); column++) {
    previous.set(column, column);
  }
  for (let row = 1; row <= a.length; row++) {
    const current = new Map<number, number>();
    let minimum = row <= limit ? row : beyond;
    if (row <= limit) current.set(0, row);
    for (
      let column = Math.max(1, row - limit);
      column <= Math.min(b.length, row + limit);
      column++
    ) {
      const value = Math.min(
        (previous.get(column) ?? beyond) + 1,
        (current.get(column - 1) ?? beyond) + 1,
        (previous.get(column - 1) ?? beyond) + (a[row - 1] === b[column - 1] ? 0 : 1)
      );
      current.set(column, value);
      minimum = Math.min(minimum, value);
    }
    if (minimum > limit) return beyond;
    previous = current;
  }
  return previous.get(b.length) ?? beyond;
}

function typoAllowance(length: number): number {
  if (length < 5) return 0;
  return length < 12 ? 1 : 2;
}

/**
 * Grade a typed answer against every accepted form.
 *
 * @param expected - Accepted answers, in the practised language.
 * @param given - What the learner typed.
 * @param language - The practised language; one not spelled letter by letter admits no typo.
 * @returns `exact`; `close` when only diacritics, case or punctuation differ; `typo` for one
 *   slip (two in a long answer); `wrong` otherwise, an empty answer included.
 */
export function grade(expected: readonly string[], given: string, language: string): AnswerGrade {
  const said = normalize(given);
  if (!said) return 'wrong';
  if (expected.some(item => normalize(item) === said)) return 'exact';
  const folded = fold(given);
  if (expected.some(item => fold(item) === folded)) return 'close';
  if (!NO_TYPO_LANGUAGES.has(language)) {
    for (const item of expected) {
      const target = fold(item);
      const allowance = typoAllowance(Array.from(target).length);
      if (allowance > 0 && distance(target, folded, allowance) <= allowance) return 'typo';
    }
  }
  return 'wrong';
}
