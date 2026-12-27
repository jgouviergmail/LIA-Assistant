/**
 * The user guide's words, per language — SERVER side only.
 *
 * One file per language (`src/data/user-guide/text/<lng>.json`) holds the whole
 * guide, so that changing a chapter is changing one entry in each of six files.
 * Only the guide's pages import this module; their client components receive a
 * view of the language being read (`view.ts`), never the five others.
 *
 * French is the source. The `src` of the other files holds, for each part (a
 * chapter, the first steps, the pages, the welcome), the fingerprint of the
 * French it translates: a French sentence that changes leaves its translations
 * behind, and `__tests__/texts.guard.test.ts` names them until they are redone
 * and recorded (`scripts/user-guide-stamp.mjs`, `docs/technical/USER_GUIDE.md`).
 *
 * The words of the search are not a translation: people look for a theme with other
 * words in each language. They stand in one file (`src/data/user-guide/search.json`),
 * the six languages of a chapter side by side.
 */

import searchWords from '@/data/user-guide/search.json';
import de from '@/data/user-guide/text/de.json';
import en from '@/data/user-guide/text/en.json';
import es from '@/data/user-guide/text/es.json';
import fr from '@/data/user-guide/text/fr.json';
import it from '@/data/user-guide/text/it.json';
import zh from '@/data/user-guide/text/zh.json';
import type { Language } from '@/i18n/settings';
import type { SettingsSectionToken } from '@/lib/settings-sections';

import type { GuideChapterId, GuideFirstStepId } from './chapters';
import type { GuidePageName } from './references';

/** The words of a scene, by the name its moments give them. May hold references. */
export type SceneWords = Readonly<Record<string, readonly string[]>>;

export interface GuideStepText {
  title: string;
  /** May hold references (`references.ts`). */
  text: string;
}

export interface GuideCaseText {
  title: string;
  /** A sentence to try as it is: it opens the chat, already written, never sent. */
  say?: string;
  /** What happens then. May hold references. */
  then: string;
}

export interface GuideChapterText {
  title: string;
  promise: string;
  cases: readonly GuideCaseText[];
  steps: readonly GuideStepText[];
  /** What each of the chapter's settings changes, in one sentence. */
  settings: Readonly<Partial<Record<SettingsSectionToken, string>>>;
  /** Limits, costs and good habits. May hold references. */
  tips: readonly string[];
  scene: SceneWords;
}

export interface GuideTexts {
  welcome: { scene: SceneWords };
  first_steps: Readonly<Record<GuideFirstStepId, GuideStepText>>;
  pages: Readonly<Record<GuidePageName, string>>;
  chapters: Readonly<Record<GuideChapterId, GuideChapterText>>;
}

/**
 * The index of a chapter, like the one at the end of a book: a word it uses, and what
 * people type instead, comma-separated. A word with nothing beside it is one the chapter
 * is the place for.
 */
export type GuideSearchNames = Readonly<Record<string, string>>;

interface GuideSearchWords {
  /** Per language, the words that say nothing of what is looked for. */
  empty: Readonly<Record<Language, string>>;
  chapters: Readonly<Record<GuideChapterId, Readonly<Record<Language, GuideSearchNames>>>>;
}

const TEXTS: Readonly<Record<Language, GuideTexts>> = { fr, en, de, es, it, zh };
const SEARCH_WORDS: GuideSearchWords = searchWords;

/** The guide's words in one language. */
export function guideTexts(lng: Language): GuideTexts {
  return TEXTS[lng];
}

/** The words that say nothing of what is looked for, in one language. */
export function guideEmptyWords(lng: Language): string {
  return SEARCH_WORDS.empty[lng];
}

/** What a chapter is looked for by, in one language. */
export function guideSearchNames(lng: Language, id: GuideChapterId): GuideSearchNames {
  return SEARCH_WORDS.chapters[id][lng];
}
