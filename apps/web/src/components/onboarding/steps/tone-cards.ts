/**
 * Which tones the tour shows, the face that goes with each, and the facts of an answer.
 *
 * The tour has one answer written for each of five tones (`onboarding.tone.samples.<code>`).
 * The catalogue is the instance's: an operator adds personalities and removes them, so the
 * tour shows its five where the instance holds them, fills up with the instance's own where it
 * does not, and never leaves out the personality in force: the person finds theirs among the
 * cards, whatever it is.
 */
import type { EyeExpression } from '@/components/eyes/expression-engine';
import type { PersonalityListItem } from '@/types/personality';

/** The tones the tour has an answer written for, from the most sober to the most biting. */
export const TOUR_TONE_CODES = ['normal', 'friend', 'professor', 'enthusiastic', 'cynic'] as const;

export type TourToneCode = (typeof TOUR_TONE_CODES)[number];

/** How many cards the tour shows, the personality in force apart. */
export const TOUR_TONE_COUNT = TOUR_TONE_CODES.length;

/**
 * @param code - A personality's code.
 * @returns Whether the tour has an answer written in that tone.
 */
export function isTourToneCode(code: string): code is TourToneCode {
  return (TOUR_TONE_CODES as readonly string[]).includes(code);
}

/**
 * @param personalities - The catalogue of the instance.
 * @param current - The personality in force, when it is known.
 * @returns The cards of the step: the tones the tour has an answer for, in its own order, then
 *   the catalogue's own up to the same number, then the personality in force if it is not there.
 */
export function toneCards(
  personalities: readonly PersonalityListItem[],
  current: PersonalityListItem | null
): readonly PersonalityListItem[] {
  const written = TOUR_TONE_CODES.flatMap(
    code => personalities.find(personality => personality.code === code) ?? []
  );
  const others = personalities.filter(personality => !written.includes(personality));
  const cards = [...written, ...others].slice(0, TOUR_TONE_COUNT);
  const shown = current !== null && cards.some(card => card.id === current.id);
  return current === null || shown ? cards : [...cards, current];
}

export type ToneLedeKey = 'lede' | 'lede_some' | 'lede_all' | 'lede_wait';

/**
 * @param shown - How many cards the step shows.
 * @param total - How many personalities the instance holds.
 * @returns The sentences of the step's paragraph (`onboarding.tone.<key>`; `lede` takes the
 *   count): nothing is counted while no card is shown, and nothing invites to touch another
 *   tone where there is only one.
 */
export function toneLedeKeys(shown: number, total: number): readonly ToneLedeKey[] {
  if (shown === 0) return ['lede_wait'];
  if (total <= 1) return ['lede'];
  return ['lede', shown < total ? 'lede_some' : 'lede_all'];
}

const FACES: Record<TourToneCode, EyeExpression> = {
  normal: 'neutral',
  friend: 'tender',
  professor: 'attentive',
  enthusiastic: 'excited',
  cynic: 'wink',
};

/**
 * @param code - A personality's code.
 * @returns The face the companion makes when it speaks in that tone; a calm one for a tone
 *   the tour does not know.
 */
export function toneFace(code: string): EyeExpression {
  return isTourToneCode(code) ? FACES[code] : 'neutral';
}

export interface SamplePart {
  text: string;
  /** A fact of the answer, the same in every tone. */
  fact: boolean;
}

const FACT = /<fact>(.*?)<\/fact>/gs;

/**
 * @param text - An answer as the translation files hold it, its facts between `<fact>` marks.
 * @returns The answer in parts, each one a fact or the words around the facts.
 */
export function sampleParts(text: string): SamplePart[] {
  const parts: SamplePart[] = [];
  let read = 0;
  for (const match of text.matchAll(FACT)) {
    if (match.index > read) parts.push({ text: text.slice(read, match.index), fact: false });
    parts.push({ text: match[1], fact: true });
    read = match.index + match[0].length;
  }
  if (read < text.length) parts.push({ text: text.slice(read), fact: false });
  return parts;
}

export interface SampleLine {
  /** The answer as it is read, its marks taken out. */
  text: string;
  /** Where its facts stand, in letters, the end excluded. */
  marks: readonly (readonly [start: number, end: number])[];
}

/**
 * @param text - An answer as the translation files hold it, its facts between `<fact>` marks.
 * @returns The answer as one line, and where its facts stand in it. Positions count letters,
 *   as the line is written: an emoji is one letter, though it is stored as two units.
 */
export function sampleLine(text: string): SampleLine {
  const marks: [number, number][] = [];
  let line = '';
  let letters = 0;
  for (const part of sampleParts(text)) {
    const length = Array.from(part.text).length;
    if (part.fact) marks.push([letters, letters + length]);
    line += part.text;
    letters += length;
  }
  return { text: line, marks };
}
