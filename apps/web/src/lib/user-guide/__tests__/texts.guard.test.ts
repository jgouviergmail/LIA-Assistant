/**
 * The guide says the same thing in six languages, and says it of the
 * application as it is.
 *
 * What a reader would find out of date fails here instead: a sentence that
 * names a renamed key or a removed setting, a chapter whose settings changed
 * without their explanation, a scene short of a word, a translation that still
 * tells the French of last month.
 */

import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import searchWords from '@/data/user-guide/search.json';
import { isTranslationTree } from '@/i18n/scoped-translations';
import { languages } from '@/i18n/settings';
import { DASHBOARD_DESTINATIONS } from '@/lib/dashboard-nav';

import {
  GUIDE_SOURCE,
  GUIDE_TRANSLATIONS,
  guideParts,
  partsBehind,
} from '../../../../scripts/user-guide-parts.mjs';
import { GUIDE_CHAPTER_IDS, GUIDE_FIRST_STEP_IDS, guideChapter } from '../chapters';
import { guidePageName, guideReferences } from '../references';
import type { SceneWords } from '../texts';
import { guideChapterView, guideHomeView } from '../view';
import {
  GUIDE_CHAPTER_VISUALS,
  GUIDE_WELCOME_SCENE,
  type SceneBeat,
  type SceneBeatKind,
} from '../visuals';
import { guideFile, labelsOf, stringsIn } from './catalogue';

const FRENCH = guideFile(GUIDE_SOURCE);

/** What two languages must share: the keys, the lengths, the references; never the words. */
function shape(value: unknown): unknown {
  if (typeof value === 'string') return [...guideReferences(value)].sort();
  if (Array.isArray(value)) return value.map(shape);
  if (!isTranslationTree(value)) return typeof value;
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, shape(item)]));
}

/**
 * Words of the trade, in the six languages. The reader has never met them: the guide says
 * « the person who runs your server », not « the administrators of the instance ».
 */
const TRADE_WORDS =
  /\b(?:(?<!for )instan(?:ces?|cias?|z(?:en)?)|istanz[ae]|administrat(?:eur|or|rice)\w*|administrador\w*|amministrat(?:or[ei]|rice)|tokens?|prompts?|(?:back|front)end|endpoints?|plugins?|workflows?)\b|实例|管理员|令牌|提示词/i;
/** Apart, for their capitals: « le api » are bees in Italian. */
const TRADE_ACRONYMS = /\b(?:API|JSON|LLM|MCP|OAuth|URL)\b/;

/** A sentence without its references: a label is written by the interface, not by the guide. */
const ownWords = (text: string): string => text.replace(/\[\[[^\]]*\]\]/g, '');

/** How many words a moment reads: the numbers `visuals.ts` gives in words. */
const WORDS: Readonly<Record<SceneBeatKind, readonly number[] | 'one per icon' | 'two per icon'>> =
  {
    ask: [1],
    answer: [1],
    done: [1],
    voice: [1],
    work: 'one per icon',
    tiles: 'two per icon',
    card: [2, 3, 4],
    files: [2, 3, 4],
    page: [2, 3, 4, 5],
    notice: [2],
    rule: [2],
    people: [3],
    board: [4],
    agenda: [4, 6, 8],
    approve: [],
    switches: [],
  };

function allowedCounts(beat: SceneBeat): readonly number[] {
  const rule = WORDS[beat.kind];
  if (typeof rule !== 'string') return rule;
  const icons = 'icons' in beat ? beat.icons.length : 0;
  return [rule === 'one per icon' ? icons : 2 * icons];
}

const SCENES: readonly { name: string; scene: readonly SceneBeat[]; words: SceneWords }[] = [
  { name: 'welcome', scene: GUIDE_WELCOME_SCENE, words: FRENCH.welcome.scene },
  ...GUIDE_CHAPTER_IDS.map(id => ({
    name: id,
    scene: GUIDE_CHAPTER_VISUALS[id].scene,
    words: FRENCH.chapters[id].scene,
  })),
];

describe('the French of the guide', () => {
  it('holds the words of each chapter and of each first step, and of none that is gone', () => {
    // The types ask for the words of a new one; the words of a withdrawn one would stay.
    expect(Object.keys(FRENCH.chapters).sort()).toEqual([...GUIDE_CHAPTER_IDS].sort());
    expect(Object.keys(FRENCH.first_steps).sort()).toEqual([...GUIDE_FIRST_STEP_IDS].sort());
    expect(Object.keys(searchWords.chapters).sort()).toEqual([...GUIDE_CHAPTER_IDS].sort());
  });

  it('describes every page of the header, and no other', () => {
    expect(Object.keys(FRENCH.pages).sort()).toEqual(
      DASHBOARD_DESTINATIONS.map(destination => guidePageName(destination.segment)).sort()
    );
  });

  it.each(GUIDE_CHAPTER_IDS)('chapter %s stays short', id => {
    // A guide grows by one sentence per feature until nobody reads it. The uses stand in a
    // row of three; what is less than one of them is a tip, or belongs to the help page.
    const { cases, steps, tips } = FRENCH.chapters[id];
    expect(cases).toHaveLength(3);
    expect(steps.length).toBeLessThanOrEqual(4);
    expect(tips.length).toBeLessThanOrEqual(3);
  });

  it.each(GUIDE_CHAPTER_IDS)('chapter %s says why each of its settings matters', id => {
    const { requires, refines } = guideChapter(id);
    expect(Object.keys(FRENCH.chapters[id].settings).sort()).toEqual(
      [...requires, ...refines].sort()
    );
  });

  it.each(SCENES)('the scene of $name has its words, and no word left over', ({ scene, words }) => {
    const spoken = scene.filter(beat => 'words' in beat);
    const miscounted = spoken.filter(
      beat => !allowedCounts(beat).includes(words[beat.words]?.length ?? 0)
    );
    expect(miscounted).toEqual([]);
    expect(Object.keys(words).sort()).toEqual(spoken.map(beat => beat.words).sort());
    // Six moments of 0.7 s: past that, a scene would need a pause control (WCAG 2.2.2).
    expect(scene.length).toBeLessThanOrEqual(6);
  });
});

describe.each(languages)('the guide in %s', lng => {
  const file = guideFile(lng);

  it('has the parts, the lengths and the references of the French', () => {
    const { src: _src, ...texts } = file;
    expect(shape(texts)).toEqual(shape(FRENCH));
  });

  it('holds no empty, padded or hand-drawn text', () => {
    const { src: _src, ...texts } = file;
    // « Settings › Features » is written by the page, from the settings' own table.
    const wrong = stringsIn(texts).filter(text => text.trim() !== text || !text || /›/.test(text));
    expect(wrong).toEqual([]);
  });

  it('speaks to somebody who is no expert', () => {
    const { src: _src, ...texts } = file;
    const wrong = stringsIn(texts)
      .map(ownWords)
      .filter(text => TRADE_WORDS.test(text) || TRADE_ACRONYMS.test(text));
    expect(wrong, 'Say it in the words of the reader (docs/technical/USER_GUIDE.md).').toEqual([]);
  });

  it('only names what the application has', () => {
    const t = labelsOf(lng);
    // A reference to nothing throws here; a malformed one stays in the text.
    const views = [
      guideHomeView(lng, t),
      ...GUIDE_CHAPTER_IDS.map(id => guideChapterView(lng, id, t)),
    ];
    expect(stringsIn(views).filter(text => /\[\[|\]\]/.test(text))).toEqual([]);
  });
});

describe.each(GUIDE_TRANSLATIONS)('the translation in %s', name => {
  const lng = languages.find(language => language === name);

  it('translates the French of today', () => {
    if (lng === undefined) throw new Error(`${name} is not a language of the application`);
    const translation = guideFile(lng);
    expect(
      partsBehind(FRENCH, translation),
      'The French of these parts changed: translate them again in the five languages, then ' +
        'node apps/web/scripts/user-guide-stamp.mjs <parts> (docs/technical/USER_GUIDE.md).'
    ).toEqual([]);
    expect(Object.keys(translation.src ?? {})).toEqual(Object.keys(guideParts(FRENCH)));
  });
});

it('every language of the application is the source of the guide, or translates it', () => {
  expect([GUIDE_SOURCE, ...GUIDE_TRANSLATIONS].sort()).toEqual([...languages].sort());
});

it('no component of the guide carries the six languages into the browser', () => {
  const directory = join(process.cwd(), 'src', 'components', 'user-guide');
  const carriers = readdirSync(directory)
    .filter(name => name.endsWith('.tsx'))
    .filter(name =>
      /^import (?!type\b)[^;]*from '@\/lib\/user-guide\/(texts|view)'/m.test(
        readFileSync(join(directory, name), 'utf8')
      )
    );
  expect(carriers).toEqual([]);
});
