/**
 * The search of the user guide: from a few typed words to the sentence that answers.
 *
 * A reader types their own words, in any order, halfway through one, in the plural
 * the guide does not have. So:
 *
 * - empty words (« comment », « pour ») are set aside, and so is a word no chapter has:
 *   « comment annuler un rappel » looks for « annuler » and « rappel »;
 * - a word the guide does not have finds its relatives (« traduis », « traduire »), and the
 *   last one typed what it begins; one it has is taken for itself: « compte » leads to an
 *   account, never to a « compteur »;
 * - the name of a page or of a setting leads to the chapter that teaches it;
 * - a name of the index (`src/data/user-guide/search.json`) leads to the word the chapter
 *   uses instead: « prix » shows the sentence that says « budget ».
 *
 * It reads what the chapter's page shows here, and nothing else (`offeredContent`).
 * `__tests__/search.guard.test.ts` holds, in each language, what a beginner types and
 * the chapter they should land on.
 */

import { normalizeSearchText } from '@/lib/utils';

import { offeredChapters, offeredContent, type GuideOffer } from './offer';
import { guidePlainText } from './references';
import type {
  GuideChapterCard,
  GuideHomeView,
  GuideRubricId,
  GuideSearchableChapter,
} from './view';

/** A sentence of a chapter, and the rubric of its page where it stands. */
export interface GuideAnswer {
  rubric: GuideRubricId;
  /** The heading the sentence stands under, if it has one. */
  title: string | null;
  text: string;
  /** Whether it is a sentence to say to LIA. */
  said: boolean;
}

/** A word to look for, folded. */
export interface SoughtWord {
  word: string;
  /**
   * What it finds: a word the guide has, itself; another, its relatives as well, and the
   * words it begins while it is typed.
   */
  reach: 'itself' | 'relatives' | 'beginning';
}

/** A chapter that answers. */
export interface GuideFinding {
  chapter: GuideChapterCard;
  /** The sentence that says more of what was typed than the title and the promise do. */
  answer: GuideAnswer | null;
  /** What to mark there: the words typed, and those the chapter uses instead. */
  sought: readonly SoughtWord[];
}

/** Part of a text: from `start`, up to `end` excluded. */
export interface TextRange {
  start: number;
  end: number;
}

/** One or several words that count together: « mot de passe ». */
type Name = readonly SoughtWord[];

/** What a chapter is about: how it says it, and all that leads there. */
interface IndexEntry {
  key: Name;
  /** Each as it is typed, the words of the key included. */
  names: readonly (readonly string[])[];
  weight: number;
}

/** A place of a chapter's page: the title and the promise, or one sentence and its heading. */
interface Place {
  answer: GuideAnswer | null;
  texts: readonly { words: readonly string[]; weight: number }[];
}

interface IndexedChapter {
  chapter: GuideChapterCard;
  index: readonly IndexEntry[];
  /** The title and the promise first, then the page in its order. */
  places: readonly Place[];
}

export interface GuideSearchIndex {
  chapters: readonly IndexedChapter[];
  /** The words that say nothing of what is looked for. */
  empty: ReadonlySet<string>;
  /** Every word the chapters and their index hold. */
  known: ReadonlySet<string>;
}

/**
 * How much a chapter is about a word, from where it holds it: its title and what it
 * teaches (`name`), the index (`alias`), a heading or its promise, a sentence, a keyword.
 */
const WEIGHT = { name: 8, alias: 7, heading: 4, text: 2, keyword: 1 } as const;
/** What a word counts for when the guide has another of its forms. */
const OTHER_FORM = 0.8;
/** How many letters two forms of a word share at least. */
const ROOT = 4;
/** What words standing in one sentence add to the same words scattered in the chapter. */
const TOGETHER = 2;
/** The share of the best chapter's rank below which another is not an answer. */
const KEPT = 0.5;

/** Chinese runs its words together: it is read by pairs of characters, wherever they stand. */
const CHINESE = /\p{Script=Han}/u;
const WORDS = /\p{Script=Han}+|(?:(?!\p{Script=Han})[\p{L}\p{M}\p{N}])+/gu;
const ENDS_IN_A_WORD = /[\p{L}\p{M}\p{N}]$/u;
const ENDS_IN_A_VOWEL = /[aeiouy]$/;

const best = (values: readonly number[]): number => Math.max(0, ...values);

function wordsOf(text: string): readonly string[] {
  return Array.from(text.matchAll(WORDS), ([word]) => normalizeSearchText(word));
}

/** A word as it is typed and compared: a run of Chinese, pair by pair. */
function typedForm(word: string): readonly string[] {
  if (!CHINESE.test(word) || word.length < 3) return [word];
  return Array.from({ length: word.length - 1 }, (_, at) => word.slice(at, at + 2));
}

/** How many letters two words share at their beginning. */
function sharedStart(word: string, other: string): number {
  let shared = 0;
  while (shared < word.length && word[shared] === other[shared]) shared += 1;
  return shared;
}

/** « rappel » and « rappels », « contatto » and « contatti »: a last letter more, or another vowel. */
function isSameWord(word: string, other: string): boolean {
  const shared = sharedStart(word, other);
  if (shared < ROOT || shared !== Math.max(word.length, other.length) - 1) return false;
  return (
    word.length !== other.length || (ENDS_IN_A_VOWEL.test(word) && ENDS_IN_A_VOWEL.test(other))
  );
}

/** « traduis » and « traduire »: more than two thirds of their letters in common. */
function isRelative(word: string, other: string): boolean {
  const shared = sharedStart(word, other);
  return shared >= ROOT && 3 * shared > 2 * Math.max(word.length, other.length);
}

/** What to look for in the chapters: a letter typed alone says nothing yet, except in Chinese. */
function typedWords(
  query: string,
  { empty, known }: Pick<GuideSearchIndex, 'empty' | 'known'>
): readonly SoughtWord[] {
  const words = wordsOf(query)
    .filter(word => word.length > 1 || CHINESE.test(word))
    .flatMap(typedForm);
  const last = ENDS_IN_A_WORD.test(query) ? words.at(-1) : undefined;
  const has = (test: (word: string) => boolean): boolean => Array.from(known).some(test);
  const reachOf = (word: string): SoughtWord['reach'] => {
    if (known.has(word)) return 'itself';
    if (word === last && has(other => other.startsWith(word))) return 'beginning';
    return has(other => isSameWord(other, word)) ? 'itself' : 'relatives';
  };
  return [...new Set(words)]
    .filter(word => !empty.has(word))
    .map(word => ({ word, reach: reachOf(word) }));
}

/** How much a word of the guide is the one sought. */
function likeness(word: string, { word: sought, reach }: SoughtWord): number {
  if (word === sought) return 1;
  if (CHINESE.test(sought)) return Number(word.includes(sought));
  if (reach === 'beginning' && word.startsWith(sought)) return 1;
  const isForm = isSameWord(word, sought) || (reach !== 'itself' && isRelative(word, sought));
  return isForm ? OTHER_FORM : 0;
}

const among = (words: readonly string[], sought: SoughtWord): number =>
  best(words.map(word => likeness(word, sought)));

/** The places of a chapter's page, in its order, as the search weighs their words. */
function placesOf(
  chapter: GuideSearchableChapter,
  offer: GuideOffer,
  wordsOf: (text: string) => readonly string[]
): readonly Place[] {
  const { cases, steps, settings, tips } = offeredContent(chapter, offer);
  const sentence = (
    rubric: GuideRubricId,
    title: string | null,
    text: string,
    said = false
  ): Place => ({
    answer: { rubric, title, text, said },
    texts: [
      { words: wordsOf(title ?? ''), weight: WEIGHT.heading },
      { words: wordsOf(text), weight: WEIGHT.text },
    ],
  });
  return [
    {
      answer: null,
      texts: [
        { words: wordsOf(chapter.title), weight: WEIGHT.name },
        { words: wordsOf(chapter.promise), weight: WEIGHT.heading },
      ],
    },
    ...cases.flatMap(({ title, say, then }) => [
      ...(say ? [sentence('cases', title, say, true)] : []),
      sentence('cases', title, guidePlainText(then)),
    ]),
    ...steps.map(({ title, text }) => sentence('steps', title, guidePlainText(text))),
    ...settings.flatMap(({ title, why, keywords }) => {
      const setting = sentence('settings', title, why);
      const texts = [{ words: wordsOf(keywords), weight: WEIGHT.keyword }];
      return [setting, { ...setting, texts }];
    }),
    ...tips.map(tip => sentence('tips', null, guidePlainText(tip))),
  ];
}

/** Read the chapters once, for every search to come. */
export function guideSearchIndex(
  { chapters, emptyWords }: Pick<GuideHomeView, 'chapters' | 'emptyWords'>,
  offer: GuideOffer
): GuideSearchIndex {
  const empty = new Set(wordsOf(emptyWords));
  const isTelling = (word: string): boolean => !empty.has(word);
  const tellingWords = (text: string): readonly string[] => wordsOf(text).filter(isTelling);
  const entry = (weight: number, key: string, others: readonly string[] = []): IndexEntry => ({
    key: tellingWords(key).map(word => ({ word, reach: 'itself' })),
    names: [key, ...others]
      .map(name => tellingWords(name).flatMap(typedForm).filter(isTelling))
      .filter(name => name.length > 0),
    weight,
  });
  const read = offeredChapters(chapters, offer).map(chapter => ({
    chapter,
    index: [
      ...chapter.pages
        .filter(({ page }) => offer.page(page))
        .map(({ label }) => entry(WEIGHT.name, label)),
      ...offeredContent(chapter, offer).settings.map(({ title }) => entry(WEIGHT.name, title)),
      ...Object.entries(chapter.index).map(([key, others]) =>
        entry(WEIGHT.alias, key, others.split(','))
      ),
    ],
    places: placesOf(chapter, offer, tellingWords),
  }));
  const known = read.flatMap(({ index, places }) => [
    ...index.flatMap(({ names }) => names.flat()),
    ...places.flatMap(({ texts }) => texts.flatMap(({ words }) => words)),
  ]);
  return { chapters: read, empty, known: new Set(known) };
}

/** What a typed word stands for in a chapter, and how surely. */
interface Meaning {
  name: Name;
  likely: number;
}

/** What a text says of a word: the best of its meanings, each as strong as its weakest word. */
const says = (words: readonly string[], meanings: readonly Meaning[]): number =>
  best(
    meanings.map(
      ({ name, likely }) => likely * Math.min(...name.map(sought => among(words, sought)))
    )
  );

/** What a chapter says of each word typed, before knowing what that word is worth. */
function read({ chapter, index, places }: IndexedChapter, typed: readonly SoughtWord[]) {
  // A name counts once all its words are typed: « mot » alone is not « mot de passe ».
  const isTyped = (name: readonly string[]): boolean =>
    name.every(word => typed.some(sought => likeness(word, sought) > 0));
  const named = index
    .map(({ key, names, weight }) => ({
      key,
      weight,
      words: names.filter(isTyped).flat(),
    }))
    .filter(({ words }) => words.length > 0);
  const meanings = typed.map((sought): readonly Meaning[] => [
    { name: [sought], likely: 1 },
    ...named.map(({ key, words }) => ({ name: key, likely: among(words, sought) })),
  ]);
  return {
    chapter,
    sought: [...typed, ...named.flatMap(({ key }) => key)],
    about: typed.map((sought, rank) =>
      best([
        ...named.map(({ words, weight }) => weight * among(words, sought)),
        ...places.flatMap(({ texts }) =>
          texts.map(({ words, weight }) => weight * says(words, meanings[rank]))
        ),
      ])
    ),
    places: places.map(({ answer, texts }) => ({
      answer,
      // A keyword, which the page does not show, holds half of what a sentence does.
      holds: meanings.map(options =>
        best(
          texts.map(({ words, weight }) => Math.min(1, weight / WEIGHT.text) * says(words, options))
        )
      ),
    })),
  };
}

/**
 * The chapters that answer, the best one first.
 *
 * @param index - What `guideSearchIndex` read.
 * @param query - What is typed, as it is typed.
 * @returns The chapters found, or null while nothing typed can be looked for.
 */
export function searchGuide(
  index: GuideSearchIndex,
  query: string
): readonly GuideFinding[] | null {
  const typed = typedWords(query, index);
  if (typed.length === 0) return null;

  const readings = index.chapters.map(chapter => read(chapter, typed));
  // A word a few chapters share tells them apart; one they all have hardly counts.
  const worth = typed.map((_, rank) => {
    const holders = readings.filter(({ about }) => about[rank] > 0).length;
    return holders === 0 ? 0 : Math.min(1, Math.log2((readings.length + 1) / holders) / 2);
  });
  const weigh = (values: readonly number[]): number =>
    values.reduce((total, value, rank) => total + value * worth[rank], 0);

  const ranked = readings.map(({ chapter, sought, about, places }) => {
    const [head, ...sentences] = places.map(({ answer, holds }) => ({
      answer,
      held: weigh(holds),
    }));
    const { answer, held } = sentences.reduce(
      (most, place) => (place.held > most.held ? place : most),
      head
    );
    return { finding: { chapter, answer, sought }, rank: weigh(about) + TOGETHER * held };
  });
  const highest = best(ranked.map(({ rank }) => rank));
  return ranked
    .filter(({ rank }) => rank > 0 && rank >= KEPT * highest)
    .sort((left, right) => right.rank - left.rank)
    .map(({ finding }) => finding);
}

/** Where the words sought stand in a text, for the page to mark them. */
export function soughtRanges(text: string, sought: readonly SoughtWord[]): readonly TextRange[] {
  const ranges = Array.from(text.matchAll(WORDS)).flatMap(({ 0: run, index }) => {
    const held = sought.filter(item => likeness(normalizeSearchText(run), item) > 0);
    if (held.length === 0) return [];
    if (!CHINESE.test(run)) return [{ start: index, end: index + run.length }];
    // A run of Chinese is a whole sentence: only the characters sought are marked.
    return held.flatMap(({ word }) =>
      Array.from(run.matchAll(new RegExp(word, 'gu')), found => ({
        start: index + found.index,
        end: index + found.index + word.length,
      }))
    );
  });
  return ranges
    .sort((left, right) => left.start - right.start)
    .reduce<TextRange[]>((joined, range) => {
      const last = joined.at(-1);
      if (!last || range.start > last.end) return [...joined, range];
      return [...joined.slice(0, -1), { start: last.start, end: Math.max(last.end, range.end) }];
    }, []);
}
