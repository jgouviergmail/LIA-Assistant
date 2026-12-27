/** Every address the user guide leads to, built in one place. */

import { faqSectionAnchor, type FaqSection } from '@/components/faq/faq-sections';
import { destinationPath } from '@/lib/dashboard-nav';
import { settingsSectionHref, type SettingsSectionToken } from '@/lib/settings-sections';

import type { GuideChapterId, GuideGroupId, GuidePage } from './chapters';

/** Anchors of the guide's home. */
export const GUIDE_FIRST_STEPS_ANCHOR = 'first-steps';
export const GUIDE_THEMES_ANCHOR = 'themes';

/** The anchor of a family of chapters on the guide's home. */
export function guideGroupAnchor(group: GuideGroupId): string {
  return `theme-${group}`;
}

/** The help page, which the guide belongs to. */
export function helpHref(lng: string): string {
  return `/${lng}/dashboard/faq`;
}

/** The guide's home, on one of its anchors if any. */
export function guideHomeHref(lng: string, anchor?: string): string {
  const home = `${helpHref(lng)}/guide`;
  return anchor ? `${home}#${anchor}` : home;
}

/** A chapter's page. */
export function guideChapterHref(lng: string, chapter: GuideChapterId): string {
  return `${guideHomeHref(lng)}/${chapter}`;
}

/** A page of the application. */
export function guidePageHref(lng: string, page: GuidePage): string {
  return `/${lng}${destinationPath(page)}`;
}

/** A section of the settings. */
export function guideSettingHref(lng: string, setting: SettingsSectionToken): string {
  return settingsSectionHref(lng, setting);
}

/** A section of the help page. */
export function guideFaqHref(lng: string, section: FaqSection): string {
  return `${helpHref(lng)}#${faqSectionAnchor(section)}`;
}
