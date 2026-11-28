/**
 * `languageOf` — the app language a raw locale reads as, for every formatter.
 *
 * A formatter fed `i18n.language` must neither throw on, nor guess at, what
 * i18next reports: a supported code is itself, a regional tag is its base
 * language, anything else (empty, `cimode`, an unsupported language) is the
 * default one.
 */
import { describe, expect, it } from 'vitest';

import { fallbackLng, languageOf, languages } from '../settings';

describe('languageOf', () => {
  it('keeps every supported language as it is', () => {
    for (const lng of languages) expect(languageOf(lng)).toBe(lng);
  });

  it('reads a regional tag as its base language', () => {
    expect(languageOf('fr-FR')).toBe('fr');
    expect(languageOf('zh-CN')).toBe('zh');
    expect(languageOf('en-GB')).toBe('en');
  });

  it('reads anything else as the default language', () => {
    for (const raw of ['', 'cimode', 'pt-BR', 'x', null, undefined]) {
      expect(languageOf(raw)).toBe(fallbackLng);
    }
  });
});
