/**
 * What of the guide exists on THIS instance, for THIS account.
 *
 * The guide never teaches a door that is closed: a chapter, a sentence or a
 * setting that names a page or a section the instance does not offer is left
 * out. Nobody declares that by hand: it is read from the references themselves.
 */

import type { SettingsSectionToken } from '@/lib/settings-sections';

import { guideChapter, type GuideChapterId, type GuidePage } from './chapters';
import type { GuideRichText } from './references';
import type { GuideChapterContent } from './view';

/** Which doors are open. While the configuration is unknown, all of them. */
export interface GuideOffer {
  page: (page: GuidePage) => boolean;
  setting: (token: SettingsSectionToken) => boolean;
}

/** Whether every door a sentence names is open. */
export function textIsOffered(text: GuideRichText, offer: GuideOffer): boolean {
  return text.every(segment => {
    if (typeof segment === 'string' || segment.kind === 'label') return true;
    return segment.kind === 'page' ? offer.page(segment.page) : offer.setting(segment.setting);
  });
}

/** What a chapter says here: its page draws it, and the search reads nothing else. */
export function offeredContent(
  content: GuideChapterContent,
  offer: GuideOffer
): GuideChapterContent {
  return {
    cases: content.cases.filter(entry => textIsOffered(entry.then, offer)),
    steps: content.steps.filter(step => textIsOffered(step.text, offer)),
    settings: content.settings.filter(setting => offer.setting(setting.token)),
    tips: content.tips.filter(tip => textIsOffered(tip, offer)),
  };
}

/** Whether a chapter has a page or a setting to open here. */
export function chapterIsOffered(id: GuideChapterId, offer: GuideOffer): boolean {
  const { pages, requires, refines } = guideChapter(id);
  return pages.some(offer.page) || [...requires, ...refines].some(offer.setting);
}

/** The chapters this instance has something to show for, in reading order. */
export function offeredChapters<T extends { readonly id: GuideChapterId }>(
  chapters: readonly T[],
  offer: GuideOffer
): readonly T[] {
  return chapters.filter(chapter => chapterIsOffered(chapter.id, offer));
}
