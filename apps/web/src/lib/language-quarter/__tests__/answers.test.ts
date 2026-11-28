import { describe, expect, it } from 'vitest';

import { RATING_OF, fold, grade, normalize } from '../answers';
import vectors from './answer-vectors.json';

describe('the browser grades a typed answer like the server', () => {
  it.each(vectors.map(vector => [`${vector.language}:${JSON.stringify(vector.given)}`, vector]))(
    '%s',
    (_, vector) => {
      expect(grade(vector.expected, vector.given, vector.language)).toBe(vector.grade);
    }
  );

  it('maps each grade to one scheduler rating', () => {
    expect(RATING_OF).toEqual({ exact: 3, close: 2, typo: 2, wrong: 1 });
  });

  it('normalises away form, never meaning', () => {
    expect(normalize('  « Bonjour ! »  ')).toBe('bonjour');
    expect(normalize('I’m  here')).toBe("i'm here");
    expect(normalize('Straße')).toBe('straße');
  });

  it('folds diacritics, punctuation and ß away', () => {
    expect(fold('¿Dónde está?')).toBe('donde esta');
    expect(fold('Straße')).toBe('strasse');
    expect(fold("s'il vous plaît")).toBe('s il vous plait');
  });

});
