/**
 * The companion's film exists in every language of the site, and each address names the file it
 * serves (owner request 2026-12-19; `lib/landing/companion-film.ts`, ADR-330 amendment 2026-12-19).
 *
 * Ways for it to rot that nothing else would notice: a language added to the site without a film
 * ships a 404 under a poster; a film re-rendered without its manifest keeps the old revision, so
 * the edge serves the old film; a file left behind ships for nothing.
 */

import { createHash } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { languages } from '@/i18n/settings';

import {
  COMPANION_FILM_DIRECTORY,
  COMPANION_FILM_LANGUAGES,
  COMPANION_FILM_MANIFEST,
  companionFilmLanguage,
  companionFilmPath,
  type CompanionFilmRevisions,
} from '../companion-film';

const PUBLIC_DIR = join(__dirname, '..', '..', '..', '..', 'public');
const onDisk = (publicPath: string): string =>
  join(PUBLIC_DIR, ...publicPath.split('/').filter(Boolean));
const REGENERATE = 'run: pwsh devices/companion/tools/sim/render-video.ps1';
const KINDS = ['webm', 'mp4', 'poster'] as const;

const MANIFEST: { films: Record<string, CompanionFilmRevisions & { seconds: number }> } =
  JSON.parse(readFileSync(onDisk(COMPANION_FILM_MANIFEST), 'utf8'));

describe('the companion film', () => {
  it('speaks every language of the site, and English to any other', () => {
    expect([...COMPANION_FILM_LANGUAGES].sort()).toEqual([...languages].sort());
    expect(Object.keys(MANIFEST.films).sort()).toEqual([...COMPANION_FILM_LANGUAGES].sort());
    expect(companionFilmLanguage('pt')).toBe('en');
    expect(companionFilmLanguage('zh')).toBe('zh');
  });

  it('names each file at the revision of what it holds', () => {
    const stale = COMPANION_FILM_LANGUAGES.flatMap(language =>
      KINDS.filter(kind => {
        const bytes = readFileSync(onDisk(companionFilmPath(language, kind)));
        const revision = createHash('sha256').update(bytes).digest('hex').slice(0, 12);
        return MANIFEST.films[language]?.[kind] !== revision;
      }).map(kind => `${language}.${kind}`)
    );
    expect(stale, REGENERATE).toEqual([]);
  });

  it('holds nothing beside its films and its manifest', () => {
    const expected = [
      COMPANION_FILM_MANIFEST,
      ...COMPANION_FILM_LANGUAGES.flatMap(language =>
        KINDS.map(kind => companionFilmPath(language, kind))
      ),
    ].map(path => path.slice(COMPANION_FILM_DIRECTORY.length + 1));
    expect(readdirSync(onDisk(COMPANION_FILM_DIRECTORY)).sort(), REGENERATE).toEqual(
      expected.sort()
    );
  });

  it('is long enough to show the whole repertoire, and short enough to stay a picture', () => {
    for (const language of COMPANION_FILM_LANGUAGES) {
      const seconds = MANIFEST.films[language]?.seconds ?? 0;
      expect(seconds, language).toBeGreaterThan(60);
      expect(seconds, language).toBeLessThan(600);
    }
  });
});
