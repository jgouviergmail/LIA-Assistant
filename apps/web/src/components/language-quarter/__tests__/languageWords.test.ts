import { describe, expect, it } from 'vitest';

import en from '../../../../locales/en/translation.json';
import { DRILL_WORDS, LANGUAGE_WORDS } from '../languageWords';

/** The sentence a dotted key names in the English locale, or nothing. */
function sentence(key: string): unknown {
  let node: unknown = en;
  for (const part of key.split('.')) {
    if (typeof node !== 'object' || node === null) return undefined;
    const next: unknown = new Map(Object.entries(node)).get(part);
    node = next;
  }
  return node;
}

const WORDINGS = { quarter: LANGUAGE_WORDS, exercises: DRILL_WORDS };
const PAIRS = Object.entries(WORDINGS).flatMap(([name, words]) =>
  Object.entries(words).map(([word, key]) => [name, word, key ?? ''] as const)
);

describe('the quarter wording of the Theatre', () => {
  it.each(PAIRS)('the %s wording rewords %s with a sentence that exists', (_, word, key) => {
    expect(typeof sentence(word)).toBe('string');
    expect(typeof sentence(key)).toBe('string');
  });

  it('keeps the placeholders of the Theatre sentence it replaces', () => {
    const holes = (text: unknown) => String(text).match(/\{\{\w+\}\}/g) ?? [];
    for (const [name, word, key] of PAIRS)
      expect(holes(sentence(key)), `${name}: ${word}`).toEqual(holes(sentence(word)));
  });

  it('words an exercise set as the quarter does, but for its start, its end and its notes', () => {
    // A nested wording replaces the quarter's whole: a word it forgot would fall back to the Theatre.
    for (const word of Object.keys(LANGUAGE_WORDS))
      expect(Object.keys(DRILL_WORDS), word).toContain(word);
    expect(DRILL_WORDS['theatre.start']).not.toBe(LANGUAGE_WORDS['theatre.start']);
    expect(DRILL_WORDS['theatre.stop']).not.toBe(LANGUAGE_WORDS['theatre.stop']);
    // A set has no partner to keep the notes from.
    expect(DRILL_WORDS['theatre.notes_hint']).not.toBe(LANGUAGE_WORDS['theatre.notes_hint']);
  });
});
