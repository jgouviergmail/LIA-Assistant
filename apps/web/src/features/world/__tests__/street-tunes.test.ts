/**
 * The street musician plays tunes everybody knows where the quarter's language is spoken (owner's
 * request, 20 Nov): several per language, picked at random, never the same twice running.
 */
import { describe, expect, it } from 'vitest';
import type { PracticeLanguage } from '@/types/training';
import { SOUND_FILES } from '../audio/catalogue';
import { folkCue } from '../audio/cosmetic-cues';
import { STREET_TUNES, StreetRepertoire, nextTune, type StreetTune } from '../audio/street-tunes';

const LANGUAGES = Object.keys(STREET_TUNES) as PracticeLanguage[];

/** A seeded throw of the dice, the same for every run. */
function dice(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 2 ** 32;
  };
}

describe("the street musician's repertoire", () => {
  it('holds tunes for every language the quarter speaks, each of one language, each a sound', () => {
    expect([...LANGUAGES].sort()).toEqual(['de', 'en', 'es', 'fr', 'it', 'zh-CN']);
    const all: StreetTune[] = LANGUAGES.flatMap(language => [...STREET_TUNES[language]]);
    expect(new Set(all).size).toBe(all.length);
    for (const language of LANGUAGES)
      expect(STREET_TUNES[language].length, language).toBeGreaterThanOrEqual(2);
    for (const tune of all) expect(Object.hasOwn(SOUND_FILES, tune), tune).toBe(true);
    // Nothing in the catalogue is a tune that nobody plays.
    const files = Object.keys(SOUND_FILES).filter(id => id.startsWith('tune-'));
    expect(files.sort()).toEqual([...all].sort());
  });

  it('never plays the same tune twice running, whatever the dice say', () => {
    for (const language of LANGUAGES)
      for (const last of STREET_TUNES[language])
        for (const roll of [0, 0.5, 0.999999]) {
          const next = nextTune(language, last, () => roll);
          expect(STREET_TUNES[language]).toContain(next);
          expect(next).not.toBe(last);
        }
  });

  it('comes round to every tune of the language in a few greetings', () => {
    for (const language of LANGUAGES) {
      const roll = dice(LANGUAGES.indexOf(language) + 7);
      const heard = new Set<StreetTune>();
      let last: StreetTune | null = null;
      for (let greeting = 0; greeting < 30; greeting++) {
        last = nextTune(language, last, roll);
        heard.add(last);
      }
      expect([...heard].sort(), language).toEqual([...STREET_TUNES[language]].sort());
    }
  });

  it('plays from the language asked, whatever was just played in another', () => {
    for (const roll of [0, 0.999999])
      expect(STREET_TUNES.it).toContain(nextTune('it', STREET_TUNES.fr[0], () => roll));
  });
});

describe('what the quarter sounds like', () => {
  it("rings a keeper's shop bell at a greeting, the residents greeting with their voice alone", () => {
    expect(folkCue('keeper.cafe')).toBe('shop-bell');
    expect(folkCue('keeper.market')).toBe('shop-bell');
    expect(folkCue('resident.painter')).toBeNull();
    // The musician is heard already, playing to whoever comes within earshot.
    expect(folkCue('resident.musician')).toBeNull();
  });

  it("has the musician play in the quarter's language, never the same piece twice running", () => {
    const repertoire = new StreetRepertoire(() => 0);
    const first = repertoire.next('de');
    const second = repertoire.next('de');
    expect(STREET_TUNES.de).toContain(first);
    expect(STREET_TUNES.de).toContain(second);
    expect(second).not.toBe(first);
    // The person chooses Mandarin: his next piece is a Chinese one.
    expect(STREET_TUNES['zh-CN']).toContain(repertoire.next('zh-CN'));
  });
});
