/**
 * A beginner finds what they look for in the guide, in each language.
 *
 * The search reads the chapters as they are written, with an index of the words people
 * type instead (`src/data/user-guide/search.json`). Rewriting a sentence can take away
 * the word an entry leads to, and the answer with it: so what beginners type
 * (`beginner-queries.ts`) is looked for here in the words that ship.
 */

import { describe, expect, it } from 'vitest';

import { languages } from '@/i18n/settings';
import { DASHBOARD_DESTINATIONS } from '@/lib/dashboard-nav';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import { isSettingsSectionToken } from '@/lib/settings-sections';
import { normalizeSearchText } from '@/lib/utils';

import { GUIDE_CHAPTER_IDS, guideChapter, type GuideChapterId } from '../chapters';
import { guidePlainText } from '../references';
import { guideSearchIndex, searchGuide } from '../search';
import { guideHomeView, type GuideSearchableChapter } from '../view';
import { BEGINNER_QUERIES, EMPTY_QUERIES, UNANSWERED_QUERIES } from './beginner-queries';
import { labelsOf } from './catalogue';

const EVERYTHING = { page: () => true, setting: () => true };

/** All a chapter's page says, folded as the search folds it. */
function pageOf({ title, promise, cases, steps, settings, tips }: GuideSearchableChapter): string {
  return normalizeSearchText(
    [
      title,
      promise,
      ...cases.flatMap(entry => [entry.title, entry.say ?? '', guidePlainText(entry.then)]),
      ...steps.flatMap(step => [step.title, guidePlainText(step.text)]),
      ...settings.flatMap(setting => [setting.title, setting.why]),
      ...tips.map(guidePlainText),
    ].join('\n')
  );
}

interface TaughtName {
  labelKey: string;
  chapters: readonly GuideChapterId[];
}

/** Each page and each setting a chapter teaches, by the label the screen shows. */
const TAUGHT: readonly TaughtName[] = [
  ...DASHBOARD_DESTINATIONS.map(({ segment, labelKey }) => ({
    labelKey,
    chapters: GUIDE_CHAPTER_IDS.filter(id => guideChapter(id).pages.includes(segment)),
  })),
  ...Object.entries(SETTINGS_SEARCH_META).map(([token, { titleKey }]) => ({
    labelKey: titleKey,
    chapters: GUIDE_CHAPTER_IDS.filter(id => {
      const { requires, refines } = guideChapter(id);
      return isSettingsSectionToken(token) && [...requires, ...refines].includes(token);
    }),
  })),
].filter(({ chapters }) => chapters.length > 0);

describe.each(languages)('the search of the guide in %s', lng => {
  const t = labelsOf(lng);
  const view = guideHomeView(lng, t);
  const index = guideSearchIndex(view, EVERYTHING);
  const first = (query: string) => searchGuide(index, query)?.[0]?.chapter.id;

  it('leads what a beginner types to the right chapter', () => {
    const missed = GUIDE_CHAPTER_IDS.flatMap(id =>
      BEGINNER_QUERIES[id][lng]
        .filter(query => first(query) !== id)
        .map(query => `« ${query} » leads to ${first(query)}, not to ${id}`)
    );
    expect(missed).toEqual([]);
  });

  it('finds a chapter by its title', () => {
    expect(view.chapters.map(({ title }) => first(title))).toEqual(GUIDE_CHAPTER_IDS);
  });

  it('leads from the name of a page or of a setting to a chapter that teaches it', () => {
    const missed = TAUGHT.flatMap(({ labelKey, chapters }) => {
      const name = t(labelKey);
      // A chapter may be called by that very name: « Documents » is a setting, and a theme.
      const called = view.chapters.filter(({ title }) =>
        normalizeSearchText(title).includes(normalizeSearchText(name))
      );
      const found = first(name);
      const right = [...chapters, ...called.map(({ id }) => id)];
      return found && right.includes(found)
        ? []
        : [`« ${name} » leads to ${found}, not to ${right}`];
    });
    expect(missed).toEqual([]);
  });

  it('leads from each name of the index to its chapter', () => {
    const lost = view.chapters.flatMap(chapter =>
      Object.values(chapter.index)
        .flatMap(names => names.split(','))
        .map(name => name.trim())
        .filter(name => name !== '')
        .filter(name => !searchGuide(index, name)?.some(found => found.chapter.id === chapter.id))
        .map(name => `${chapter.id}: « ${name} »`)
    );
    expect(lost).toEqual([]);
  });

  it('leads to words the chapters still say', () => {
    const lost = view.chapters.flatMap(chapter => {
      const page = pageOf(chapter);
      return Object.keys(chapter.index)
        .filter(word => !page.includes(normalizeSearchText(word)))
        .map(word => `${chapter.id}: « ${word} »`);
    });
    expect(lost).toEqual([]);
  });

  it('says when the guide has nothing, and leaves alone what names nothing', () => {
    const answers = (queries: readonly string[]) =>
      queries.map(query => searchGuide(index, query)?.map(({ chapter }) => chapter.id) ?? null);
    expect(answers(UNANSWERED_QUERIES[lng])).toEqual(UNANSWERED_QUERIES[lng].map(() => []));
    expect(answers(EMPTY_QUERIES[lng])).toEqual(EMPTY_QUERIES[lng].map(() => null));
  });
});
