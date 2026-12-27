/**
 * The guide covers the whole application, and keeps covering it.
 *
 * A page of the header, a section of the settings or a section of the help that
 * no chapter mentions is a feature a new user never hears of. So adding one reds
 * this test until it enters a chapter (`chapters.ts`) or is left out with its
 * reason (`GUIDE_LEFT_OUT`). Removing one needs no test: it no longer compiles.
 */

import { describe, expect, it } from 'vitest';

import { FAQ_SECTIONS } from '@/components/faq/faq-sections';
import { DASHBOARD_DESTINATIONS } from '@/lib/dashboard-nav';
import { isSettingsSectionToken, SETTINGS_SECTIONS } from '@/lib/settings-sections';

import {
  GUIDE_CHAPTER_IDS,
  GUIDE_GROUPS,
  GUIDE_LEFT_OUT,
  guideChapter,
  isAdministrationSetting,
} from '../chapters';

const CHAPTERS = GUIDE_CHAPTER_IDS.map(guideChapter);

interface Doors {
  what: string;
  /** Where a chapter names it. */
  field: string;
  offered: readonly string[];
  taught: readonly string[];
  leftOut: Readonly<Record<string, string>>;
}

const DOORS: readonly Doors[] = [
  {
    what: 'page of the header',
    field: 'pages',
    offered: DASHBOARD_DESTINATIONS.map(destination => destination.segment),
    taught: CHAPTERS.flatMap(chapter => chapter.pages),
    leftOut: GUIDE_LEFT_OUT.pages,
  },
  {
    what: 'section of the settings',
    field: 'requires or refines',
    offered: Object.keys(SETTINGS_SECTIONS)
      .filter(isSettingsSectionToken)
      .filter(token => !isAdministrationSetting(token)),
    taught: CHAPTERS.flatMap(chapter => [...chapter.requires, ...chapter.refines]),
    leftOut: GUIDE_LEFT_OUT.settings,
  },
  {
    what: 'section of the help',
    field: 'faq',
    offered: FAQ_SECTIONS,
    taught: CHAPTERS.flatMap(chapter => chapter.faq),
    leftOut: GUIDE_LEFT_OUT.faq,
  },
];

describe('the user guide covers the application', () => {
  it.each(DOORS)('every $what is in a chapter', ({ field, offered, taught, leftOut }) => {
    const forgotten = offered.filter(
      name => !taught.includes(name) && !Object.hasOwn(leftOut, name)
    );
    expect(
      forgotten,
      `Name it in a chapter's ${field} (src/lib/user-guide/chapters.ts) and write what it is ` +
        'for, or give GUIDE_LEFT_OUT the reason it has none: docs/technical/USER_GUIDE.md.'
    ).toEqual([]);
  });

  it.each(DOORS)('no $what is left out and taught, or left out and gone', doors => {
    const useless = Object.keys(doors.leftOut).filter(
      name => doors.taught.includes(name) || !doors.offered.includes(name)
    );
    expect(useless).toEqual([]);
  });

  it('a chapter names each of its doors once', () => {
    const twice = GUIDE_CHAPTER_IDS.filter(id => {
      const { pages, requires, refines, faq } = guideChapter(id);
      return [pages, [...requires, ...refines], faq].some(
        doors => new Set<string>(doors).size !== doors.length
      );
    });
    expect(twice).toEqual([]);
  });

  it('the chapters are written in the order they are read, family after family', () => {
    // The list of chapters gathers them by family; the previous and next links follow the table.
    const families = CHAPTERS.map(chapter => GUIDE_GROUPS.indexOf(chapter.group));
    expect(families).toEqual([...families].sort((left, right) => left - right));
    expect(new Set(families).size).toBe(GUIDE_GROUPS.length);
  });
});
