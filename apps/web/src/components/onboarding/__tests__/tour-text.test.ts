/**
 * The tour's sentences are written in the six files as plain text, so that
 * anybody can edit them; they are set for the page here, once. On a phone a
 * question mark alone at the start of a line, or the minutes of an hour cut
 * from it, is what « perfect copy » is not.
 */
import { describe, expect, it } from 'vitest';

import { polish } from '../tour-text';

const NBSP = '\u00a0';

describe('polish', () => {
  it('keeps a French sign with the word it follows', () => {
    expect(polish('fr', 'Tu préfères autre chose ?')).toBe(`Tu préfères autre chose${NBSP}?`);
    expect(polish('fr', 'À toi : confirme !')).toBe(`À toi${NBSP}: confirme${NBSP}!`);
    expect(polish('fr', 'la liste « Bien démarrer »')).toBe(
      `la liste «${NBSP}Bien démarrer${NBSP}»`
    );
  });

  it('keeps an hour and a temperature in one piece, in every language', () => {
    expect(polish('fr', 'Pluie vers 8 h 30, 14 °C')).toBe(
      `Pluie vers 8${NBSP}h${NBSP}30, 14${NBSP}°C`
    );
    expect(polish('en', 'Around 14 °C')).toBe(`Around 14${NBSP}°C`);
    expect(polish('de', 'Regen bis 11 Uhr')).toBe(`Regen bis 11${NBSP}Uhr`);
  });

  it('leaves the signs of the other languages where they are', () => {
    expect(polish('en', 'Anything else? Yes: this.')).toBe('Anything else? Yes: this.');
  });

  it('draws an apostrophe between two letters as the typographic one', () => {
    expect(polish('fr', "J'apprends à te connaître, l'essentiel d'abord")).toBe(
      'J’apprends à te connaître, l’essentiel d’abord'
    );
    expect(polish('en', "Let's go, it's LIA's turn")).toBe('Let’s go, it’s LIA’s turn');
    expect(polish('it', "Inizia dall'essenziale")).toBe('Inizia dall’essenziale');
  });

  it('leaves what is no apostrophe alone', () => {
    expect(polish('en', "'quoted' and 5' tall")).toBe("'quoted' and 5' tall");
  });
});
