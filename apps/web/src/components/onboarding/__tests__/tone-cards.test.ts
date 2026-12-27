/**
 * Which tones the tour shows, and how an answer marks its facts.
 *
 * The tour has an answer written for five tones. It shows those where the
 * instance holds them, fills up with the instance's own where it does not, and
 * never leaves out the tone in force: the person must find theirs among the cards.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { describe, expect, it } from 'vitest';

import { languages } from '@/i18n/settings';
import type { PersonalityListItem } from '@/types/personality';

import {
  sampleLine,
  sampleParts,
  toneCards,
  toneFace,
  toneLedeKeys,
  TOUR_TONE_CODES,
  TOUR_TONE_COUNT,
} from '../steps/tone-cards';

interface ToneTexts {
  samples: Record<string, string>;
  legend: string;
}

/** The step's texts as a language's file holds them. */
function toneTexts(lng: string): ToneTexts {
  const file = resolve(__dirname, `../../../../locales/${lng}/translation.json`);
  const texts = JSON.parse(readFileSync(file, 'utf8')) as { onboarding: { tone: ToneTexts } };
  return texts.onboarding.tone;
}

const personality = (code: string): PersonalityListItem => ({
  id: `p-${code}`,
  code,
  emoji: '🙂',
  is_default: false,
  title: code,
  description: `${code}, described`,
});
const codes = (cards: readonly PersonalityListItem[]) => cards.map(card => card.code);

const five = TOUR_TONE_CODES.map(personality);
const philosopher = personality('philosopher');
const pirate = personality('pirate');

describe('the tones the tour shows', () => {
  it('keeps the five it has an answer for, in its own order, whatever the list’s', () => {
    expect(codes(toneCards([...five].reverse(), null))).toEqual([...TOUR_TONE_CODES]);
  });

  it('shows no more than its five where the list is longer', () => {
    expect(codes(toneCards([philosopher, ...five, pirate], null))).toEqual([...TOUR_TONE_CODES]);
  });

  it('fills up with the list’s own, in the list’s order, where the five are not all there', () => {
    const list = [pirate, personality('cynic'), philosopher, personality('normal')];

    expect(codes(toneCards(list, null))).toEqual(['normal', 'cynic', 'pirate', 'philosopher']);
  });

  it('shows the list’s first ones where it holds none of the five', () => {
    const custom = ['a', 'b', 'c', 'd', 'e', 'f', 'g'].map(personality);

    expect(codes(toneCards(custom, null))).toEqual(['a', 'b', 'c', 'd', 'e']);
    expect(TOUR_TONE_COUNT).toBe(TOUR_TONE_CODES.length);
  });

  it('adds the tone in force when it is not among them', () => {
    expect(codes(toneCards([...five, philosopher], philosopher))).toEqual([
      ...TOUR_TONE_CODES,
      'philosopher',
    ]);
  });

  it('adds nothing twice', () => {
    expect(toneCards(five, five[4])).toHaveLength(5);
  });

  it('offers nothing for an empty list', () => {
    expect(toneCards([], null)).toEqual([]);
  });
});

describe('what the step says of the catalogue', () => {
  it('counts it, and says whether the cards are a few of it or all of it', () => {
    expect(toneLedeKeys(5, 9)).toEqual(['lede', 'lede_some']);
    expect(toneLedeKeys(6, 6)).toEqual(['lede', 'lede_all']);
  });

  it('invites to nothing where there is one personality: no other can be touched', () => {
    expect(toneLedeKeys(1, 1)).toEqual(['lede']);
  });

  it('counts nothing while no card is shown', () => {
    expect(toneLedeKeys(0, 0)).toEqual(['lede_wait']);
    expect(toneLedeKeys(0, 7)).toEqual(['lede_wait']);
  });
});

describe('the face of a tone', () => {
  it('has one for each tone the tour has an answer for, and a calm one for any other', () => {
    expect(TOUR_TONE_CODES.map(toneFace)).toEqual([
      'neutral',
      'tender',
      'attentive',
      'excited',
      'wink',
    ]);
    expect(toneFace('pirate')).toBe('neutral');
  });
});

describe('the facts of an answer', () => {
  it('are told apart from the words around them', () => {
    expect(sampleParts('Pluie <fact>jusqu’à 11 h</fact>. Puis <fact>14 °C</fact>.')).toEqual([
      { text: 'Pluie ', fact: false },
      { text: 'jusqu’à 11 h', fact: true },
      { text: '. Puis ', fact: false },
      { text: '14 °C', fact: true },
      { text: '.', fact: false },
    ]);
  });

  it('are none in a sentence that marks none', () => {
    expect(sampleParts('Sobre et factuel.')).toEqual([{ text: 'Sobre et factuel.', fact: false }]);
    expect(sampleParts('')).toEqual([]);
  });

  it('are placed in the answer as it is read, letter for letter', () => {
    const answer = sampleLine('Pluie <fact>jusqu’à 11 h</fact>. Puis <fact>14 °C</fact>.');

    expect(answer.text).toBe('Pluie jusqu’à 11 h. Puis 14 °C.');
    expect(answer.marks).toEqual([
      [6, 18],
      [25, 30],
    ]);
    expect(Array.from(answer.text).slice(6, 18).join('')).toBe('jusqu’à 11 h');
  });

  it('are counted in letters, not in the units a letter is stored in', () => {
    // An emoji is one letter and two units: the mark after it must not slip.
    const answer = sampleLine('🎉 <fact>14 °C</fact>');

    expect(answer.marks).toEqual([[2, 7]]);
    expect(Array.from(answer.text).slice(2, 7).join('')).toBe('14 °C');
  });

  // The legend under the answers says it in so many words: the same two facts in every tone.
  it.each(languages)('are the same two in every answer written in %s', lng => {
    const tone = toneTexts(lng);
    const { samples } = tone;

    expect(Object.keys(samples).sort()).toEqual([...TOUR_TONE_CODES].sort());
    for (const code of TOUR_TONE_CODES) {
      const facts = sampleParts(samples[code]).filter(part => part.fact);
      expect(facts, `${lng} ${code}`).toHaveLength(2);
      expect(facts[0].text, `${lng} ${code}`).toContain('11');
      expect(facts[1].text, `${lng} ${code}`).toContain('14');
    }
    expect(tone.legend).toContain('11');
    expect(tone.legend).toContain('14');
  });
});
