/**
 * What the guide's sentences point at.
 *
 * A text never writes the name of a screen, of a setting or of a button: it
 * writes a reference, and the reader sees the label the application uses today,
 * in their language.
 *
 *   `[[page:chat]]`            a page of the header (`home` is the root)
 *   `[[setting:connectors]]`   a section of the settings
 *   `[[label:chat.hitl.actions.confirm]]`  any label of the interface
 *
 * The first two become links. So a renamed screen renames itself in the guide,
 * and a removed one fails the build (`__tests__/texts.guard.test.ts`).
 */

import { DASHBOARD_DESTINATIONS } from '@/lib/dashboard-nav';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import { isSettingsSectionToken, type SettingsSectionToken } from '@/lib/settings-sections';

import type { GuidePage } from './chapters';

/** One piece of a sentence: plain words, or something the application names. */
export type GuideSegment =
  | string
  | { kind: 'page'; page: GuidePage; label: string }
  | { kind: 'setting'; setting: SettingsSectionToken; label: string }
  | { kind: 'label'; label: string };

export type GuideRichText = readonly GuideSegment[];

/** Resolves an i18n key in the reader's language. */
export type GuideTranslate = (key: string) => string;

const REFERENCE = /\[\[([a-z]+):([^\]]+)\]\]/g;

const HOME_NAME = 'home';

/** A page's name in the texts and their files: the root's segment is empty, a key cannot be. */
export type GuidePageName = Exclude<GuidePage, ''> | typeof HOME_NAME;

/** The name of a page in the texts' files. */
export function guidePageName(page: GuidePage): GuidePageName {
  return page === '' ? HOME_NAME : page;
}

/** The page a text names, or null. */
export function guidePageOf(name: string): GuidePage | null {
  const segment = name === HOME_NAME ? '' : name;
  return DASHBOARD_DESTINATIONS.find(entry => entry.segment === segment)?.segment ?? null;
}

/** The i18n key of a page's label in the header. */
export function guidePageLabelKey(page: GuidePage): string {
  const destination = DASHBOARD_DESTINATIONS.find(entry => entry.segment === page);
  if (!destination) throw new Error(`User guide: no page is named "${page}"`);
  return destination.labelKey;
}

function resolveReference(kind: string, value: string, t: GuideTranslate): GuideSegment {
  if (kind === 'page') {
    const page = guidePageOf(value);
    if (page !== null) return { kind, page, label: t(guidePageLabelKey(page)) };
  }
  if (kind === 'setting' && isSettingsSectionToken(value)) {
    return { kind, setting: value, label: t(SETTINGS_SEARCH_META[value].titleKey) };
  }
  if (kind === 'label') {
    const label = t(value);
    if (label !== value) return { kind, label };
  }
  throw new Error(`User guide: [[${kind}:${value}]] names nothing the application has`);
}

/**
 * Turn an authored sentence into what the page draws.
 *
 * @param text - The sentence, with its references.
 * @param t - Resolves an i18n key; an unknown key comes back as itself.
 * @returns The plain words and the resolved references, in order.
 * @throws When a reference names a page, a setting or a label that does not exist.
 */
export function resolveGuideText(text: string, t: GuideTranslate): GuideRichText {
  const segments: GuideSegment[] = [];
  let cursor = 0;
  for (const match of text.matchAll(REFERENCE)) {
    if (match.index > cursor) segments.push(text.slice(cursor, match.index));
    segments.push(resolveReference(match[1], match[2], t));
    cursor = match.index + match[0].length;
  }
  if (cursor < text.length) segments.push(text.slice(cursor));
  return segments;
}

/** The references of a sentence as they are written, for comparing two languages. */
export function guideReferences(text: string): readonly string[] {
  return Array.from(text.matchAll(REFERENCE), match => match[0]);
}

/** A sentence as plain words, for the search and for an accessible name. */
export function guidePlainText(text: GuideRichText): string {
  return text.map(segment => (typeof segment === 'string' ? segment : segment.label)).join('');
}
