import { expect, it } from 'vitest';
import { wordBounds, wordEdge } from '../word-bounds';

const text = 'Paragraph 1. A document, enfin — été 🌿.';

it('finds the word under an offset, its two edges included, else the nearest one', () => {
  expect(wordBounds(text, 4)).toEqual([0, 9]);
  expect(wordBounds(text, 0)).toEqual([0, 9]);
  expect(wordBounds(text, 9)).toEqual([0, 9]);
  const document = text.indexOf('document');
  expect(wordBounds(text, document + 3)).toEqual([document, document + 8]);
  // On punctuation or a space, the closest word is the one meant.
  const dash = text.indexOf('—');
  expect(wordBounds(text, dash)).toEqual([text.indexOf('enfin'), text.indexOf('enfin') + 5]);
  expect(wordBounds('  …  ', 2)).toBeNull();
  expect(wordBounds('', 0)).toBeNull();
});

it('moves an offset out of the word it cuts and leaves every other offset alone', () => {
  const document = text.indexOf('document');
  expect(wordEdge(text, document + 3, 'start')).toBe(document);
  expect(wordEdge(text, document + 3, 'end')).toBe(document + 8);
  // Already on an edge, between two words or after a full stop: nothing moves.
  for (const offset of [0, 9, 12, document, document + 8, text.length])
    for (const side of ['start', 'end'] as const) expect(wordEdge(text, offset, side)).toBe(offset);
  const accent = text.indexOf('été');
  expect(wordEdge(text, accent + 1, 'start')).toBe(accent);
  expect(wordEdge(text, accent + 1, 'end')).toBe(accent + 3);
});
