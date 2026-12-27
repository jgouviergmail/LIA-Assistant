/**
 * What the guide's pages send the browser: one language, every reference already
 * replaced by the label the application uses today.
 *
 * Built on the server, from the structure (`chapters.ts`), the words
 * (`texts.ts`) and the application's own tables.
 */

import type { FaqSection } from '@/components/faq/faq-sections';
import type { Language } from '@/i18n/settings';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import { SETTINGS_SECTIONS, type SettingsSectionToken } from '@/lib/settings-sections';

import {
  GUIDE_CHAPTER_IDS,
  GUIDE_FIRST_STEP_IDS,
  guideChapter,
  type GuideChapterId,
  type GuideFirstStepId,
  type GuideGroupId,
  type GuidePage,
} from './chapters';
import {
  guidePageLabelKey,
  guidePlainText,
  resolveGuideText,
  type GuidePageName,
  type GuideRichText,
  type GuideTranslate,
} from './references';
import {
  guideEmptyWords,
  guideSearchNames,
  guideTexts,
  type GuideChapterText,
  type GuideSearchNames,
  type SceneWords,
} from './texts';
import { typeset } from './typography';

/** A chapter as the lists show it. */
export interface GuideChapterCard {
  id: GuideChapterId;
  group: GuideGroupId;
  title: string;
  promise: string;
}

export interface GuideStepView {
  title: string;
  text: GuideRichText;
}

export interface GuideFirstStepView extends GuideStepView {
  id: GuideFirstStepId;
}

export interface GuideCaseView {
  title: string;
  say: string | null;
  then: GuideRichText;
}

export interface GuideSettingView {
  token: SettingsSectionToken;
  title: string;
  /** Where it is, as the settings page names it: page, tab, group. */
  path: string;
  /** What it changes for this theme. */
  why: string;
  required: boolean;
  /** What the settings' own search also finds it by. */
  keywords: string;
}

/** What a chapter says under its title. */
export interface GuideChapterContent {
  cases: readonly GuideCaseView[];
  steps: readonly GuideStepView[];
  settings: readonly GuideSettingView[];
  tips: readonly GuideRichText[];
}

/** A rubric of a chapter's page, which its anchor names. */
export type GuideRubricId = keyof GuideChapterContent;

export interface GuideChapterView extends GuideChapterCard, GuideChapterContent {
  scene: SceneWords;
  faq: readonly { section: FaqSection; title: string }[];
}

/** A chapter as the search reads it (`search.ts`). */
export interface GuideSearchableChapter extends GuideChapterCard, GuideChapterContent {
  /** The pages it teaches, as the header names them. */
  pages: readonly { page: GuidePage; label: string }[];
  index: GuideSearchNames;
}

export interface GuideHomeView {
  welcome: SceneWords;
  steps: readonly GuideFirstStepView[];
  /** What each page of the header is for. */
  pages: Readonly<Record<GuidePageName, string>>;
  chapters: readonly GuideSearchableChapter[];
  /** The words that say nothing of what is looked for. */
  emptyWords: string;
}

/** How the texts of one language become what a page shows. */
function reader(lng: Language, t: GuideTranslate) {
  const plain = (text: string): string => typeset(lng, text);
  const rich = (text: string): GuideRichText => resolveGuideText(plain(text), t);
  /** A scene shows words, never links: its references become their labels. */
  const scene = (words: SceneWords): SceneWords =>
    Object.fromEntries(
      Object.entries(words).map(([name, lines]) => [
        name,
        lines.map(line => guidePlainText(rich(line))),
      ])
    );
  return { plain, rich, scene };
}

/** Where a setting is, in the words of the settings page itself. */
function settingPath(token: SettingsSectionToken, t: GuideTranslate): string {
  return [
    t('navigation.settings'),
    t(`settings.tabs.${SETTINGS_SECTIONS[token].tab}`),
    t(`settings.groups.${SETTINGS_SEARCH_META[token].group}`),
  ].join(' › ');
}

function settingViews(
  id: GuideChapterId,
  whys: GuideChapterText['settings'],
  t: GuideTranslate,
  plain: (text: string) => string
): readonly GuideSettingView[] {
  const { requires, refines } = guideChapter(id);
  const view = (token: SettingsSectionToken, required: boolean): GuideSettingView => ({
    token,
    title: t(SETTINGS_SEARCH_META[token].titleKey),
    path: settingPath(token, t),
    why: plain(whys[token] ?? ''),
    required,
    keywords: t(SETTINGS_SEARCH_META[token].keywordsKey),
  });
  return [...requires.map(token => view(token, true)), ...refines.map(token => view(token, false))];
}

/** A chapter, ready to draw. */
export function guideChapterView(
  lng: Language,
  id: GuideChapterId,
  t: GuideTranslate
): GuideChapterView {
  const { group, faq } = guideChapter(id);
  const text = guideTexts(lng).chapters[id];
  const { plain, rich, scene } = reader(lng, t);
  return {
    id,
    group,
    title: plain(text.title),
    promise: plain(text.promise),
    cases: text.cases.map(entry => ({
      title: plain(entry.title),
      say: entry.say ?? null,
      then: rich(entry.then),
    })),
    steps: text.steps.map(step => ({ title: plain(step.title), text: rich(step.text) })),
    settings: settingViews(id, text.settings, t, plain),
    tips: text.tips.map(rich),
    scene: scene(text.scene),
    faq: faq.map(section => ({ section, title: t(`faq.sections.${section}.title`) })),
  };
}

/** Every chapter, as the lists show it. */
export function guideChapterCards(lng: Language): readonly GuideChapterCard[] {
  const { chapters } = guideTexts(lng);
  return GUIDE_CHAPTER_IDS.map(id => ({
    id,
    group: guideChapter(id).group,
    title: typeset(lng, chapters[id].title),
    promise: typeset(lng, chapters[id].promise),
  }));
}

/** A chapter without its scene, with the names it is looked for by. */
function searchable(lng: Language, id: GuideChapterId, t: GuideTranslate): GuideSearchableChapter {
  const { scene: _scene, faq: _faq, ...chapter } = guideChapterView(lng, id, t);
  const pages = guideChapter(id).pages.map(page => ({ page, label: t(guidePageLabelKey(page)) }));
  return { ...chapter, pages, index: guideSearchNames(lng, id) };
}

/** The guide's home, ready to draw. */
export function guideHomeView(lng: Language, t: GuideTranslate): GuideHomeView {
  const texts = guideTexts(lng);
  const { plain, rich, scene } = reader(lng, t);
  return {
    welcome: scene(texts.welcome.scene),
    steps: GUIDE_FIRST_STEP_IDS.map(id => ({
      id,
      title: plain(texts.first_steps[id].title),
      text: rich(texts.first_steps[id].text),
    })),
    pages: Object.fromEntries(
      Object.entries(texts.pages).map(([page, text]) => [page, plain(text)])
    ) as GuideHomeView['pages'],
    chapters: GUIDE_CHAPTER_IDS.map(id => searchable(lng, id, t)),
    emptyWords: guideEmptyWords(lng),
  };
}
