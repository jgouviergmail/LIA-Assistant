/**
 * The sentence of each page, read in the browser for ONE language.
 *
 * The guide's pages are drawn on the server, which holds its six files
 * (`texts.ts`). A client component that needs what a page is for (the guided
 * tour's plan) reads the same sentences through this door, and downloads the
 * file of the language being read, never the five others.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { languages } from '@/i18n/settings';
import { DASHBOARD_DESTINATIONS } from '@/lib/dashboard-nav';

import { loadPageSentences } from '../page-sentences';
import { guidePageName } from '../references';

const loaded = vi.hoisted(() => [] as string[]);

// Each file is the real one, and says when it is read.
vi.mock('@/data/user-guide/text/fr.json', async importOriginal => {
  loaded.push('fr');
  return importOriginal();
});
vi.mock('@/data/user-guide/text/en.json', async importOriginal => {
  loaded.push('en');
  return importOriginal();
});
vi.mock('@/data/user-guide/text/de.json', async importOriginal => {
  loaded.push('de');
  return importOriginal();
});
vi.mock('@/data/user-guide/text/es.json', async importOriginal => {
  loaded.push('es');
  return importOriginal();
});
vi.mock('@/data/user-guide/text/it.json', async importOriginal => {
  loaded.push('it');
  return importOriginal();
});
vi.mock('@/data/user-guide/text/zh.json', async importOriginal => {
  loaded.push('zh');
  return importOriginal();
});

beforeEach(() => {
  loaded.length = 0;
  vi.resetModules();
});

describe('loadPageSentences', () => {
  it('reads the file of the language asked, and of no other', async () => {
    // A fresh copy of the door: its files are then read for the first time here.
    const door = await import('../page-sentences');

    await door.loadPageSentences('de');

    expect(loaded).toEqual(['de']);
  });

  it.each(languages)('holds in %s a sentence for every page of the header', async lng => {
    const pages = await loadPageSentences(lng);

    for (const destination of DASHBOARD_DESTINATIONS) {
      const sentence = pages[guidePageName(destination.segment)];
      expect(sentence, `${lng} ${destination.segment || 'home'}`).toEqual(expect.any(String));
      expect(sentence?.trim().length, `${lng} ${destination.segment || 'home'}`).toBeGreaterThan(8);
    }
  });

  it('gives the guide’s own words, not a copy of them', async () => {
    const french = (await import('@/data/user-guide/text/fr.json')).default;

    expect(await loadPageSentences('fr')).toEqual(french.pages);
  });
});
