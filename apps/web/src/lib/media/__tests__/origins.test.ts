/**
 * How the cinema's origins are named: a country by the engine in the app's language, Québec
 * and the parts of the world by the locale, and a film's countries joined as the language
 * joins a list.
 */
import { describe, expect, it } from 'vitest';
import { CINEMA_ORIGIN_AREAS, CINEMA_ORIGIN_COUNTRIES } from '@/types/media';
import { countriesText, isCinemaOrigin, originLabel } from '../origins';

/** The locale's reader, answering a key with the key: what the locale names is seen as asked. */
const t = (key: string) => key;

describe('an origin s name', () => {
  it('names a country in the app s language, with no table of ours', () => {
    expect(originLabel('us', t, 'fr')).toBe('États-Unis');
    expect(originLabel('gb', t, 'fr')).toBe('Royaume-Uni');
    expect(originLabel('kr', t, 'en')).toBe('South Korea');
    expect(originLabel('de', t, 'de')).toBe('Deutschland');
    expect(originLabel('jp', t, 'zh')).toBe('日本');
  });

  it('leaves Québec and the parts of the world to the locale: they are no ISO country', () => {
    expect(originLabel('qc', t, 'fr')).toBe('media.cinema.origins.qc');
    for (const area of CINEMA_ORIGIN_AREAS) {
      expect(originLabel(area, t, 'fr')).toBe(`media.cinema.origins.${area}`);
    }
  });

  it('names every country offered in every language of the app', () => {
    for (const lang of ['en', 'fr', 'de', 'es', 'it', 'zh'] as const) {
      for (const origin of CINEMA_ORIGIN_COUNTRIES) {
        const name = originLabel(origin, t, lang);
        // A name, never the bare code the engine falls back on when it knows none.
        expect(name, `${origin} in ${lang}`).not.toBe(origin.toUpperCase());
        expect(name.trim(), `${origin} in ${lang}`).not.toBe('');
      }
    }
  });
});

describe('a value read from a list', () => {
  it('is an origin only when declared', () => {
    expect(isCinemaOrigin('kr')).toBe(true);
    expect(isCinemaOrigin('latin_america')).toBe(true);
    expect(isCinemaOrigin('')).toBe(false);
    expect(isCinemaOrigin('KR')).toBe(false);
    expect(isCinemaOrigin('mars')).toBe(false);
    expect(isCinemaOrigin(null)).toBe(false);
  });
});

describe('a film s countries', () => {
  it('names them and joins them as the language joins a list', () => {
    expect(countriesText(['FR'], 'fr')).toBe('France');
    expect(countriesText(['US', 'DE'], 'fr')).toBe('États-Unis et Allemagne');
    expect(countriesText(['US', 'GB', 'FR'], 'en')).toBe(
      'United States, United Kingdom, and France'
    );
  });

  it('keeps a code the engine does not know rather than dropping the country', () => {
    // TMDB's own code for Czechoslovakia is no ISO region: it stays as written.
    expect(countriesText(['XC', 'FR'], 'fr')).toBe('XC et France');
  });
});
