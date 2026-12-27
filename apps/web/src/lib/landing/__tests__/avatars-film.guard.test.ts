/**
 * The avatars' film is the one its record describes, and its words exist in every language of the
 * site (owner request 2026-12-20; `lib/landing/avatars-film.ts`, ADR-425 and ADR-330).
 *
 * Ways for it to rot that nothing else would notice: a film shot again without its record keeps
 * the old address, so the edge serves the old film; a scene added to the film without its words
 * shows the line of the one before; a file left behind ships for nothing.
 */

import { createHash } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { languages } from '@/i18n/settings';

import {
  AVATARS_FILM_DIRECTORY,
  AVATARS_FILM_MANIFEST,
  AVATARS_FILM_PARTS,
  avatarsFilmPath,
  avatarsFilmSources,
  partAt,
  type AvatarsFilmRecord,
} from '../avatars-film';

const ROOT = join(__dirname, '..', '..', '..', '..');
const onDisk = (publicPath: string): string =>
  join(ROOT, 'public', ...publicPath.split('/').filter(Boolean));
const REGENERATE = 'run: node apps/web/e2e/capture/avatars-film/render.mjs';
const KINDS = ['webm', 'mp4', 'poster'] as const;
const RECORD: AvatarsFilmRecord = JSON.parse(readFileSync(onDisk(AVATARS_FILM_MANIFEST), 'utf8'));

describe('the film of the avatars', () => {
  it('names each file at the revision of what it holds', () => {
    const sources = avatarsFilmSources(RECORD);
    for (const kind of KINDS) {
      const revision = createHash('sha256')
        .update(readFileSync(onDisk(avatarsFilmPath(kind))))
        .digest('hex')
        .slice(0, 12);
      expect(RECORD[kind], `${kind}: ${REGENERATE}`).toBe(revision);
      expect(sources[kind]).toBe(`${avatarsFilmPath(kind)}?v=${revision}`);
    }
  });

  it('holds nothing beside the film, its poster and its record', () => {
    expect(readdirSync(onDisk(AVATARS_FILM_DIRECTORY)).sort(), REGENERATE).toEqual(
      [AVATARS_FILM_MANIFEST, ...KINDS.map(avatarsFilmPath)]
        .map(path => path.slice(AVATARS_FILM_DIRECTORY.length + 1))
        .sort()
    );
  });

  it('stays light enough for a page: what one visitor downloads, in either encoding', () => {
    for (const kind of ['webm', 'mp4'] as const)
      expect(readFileSync(onDisk(avatarsFilmPath(kind))).length, kind).toBeLessThan(10_000_000);
    expect(readFileSync(onDisk(avatarsFilmPath('poster'))).length).toBeLessThan(150_000);
  });

  it('says when each of its parts begins, one after the other', () => {
    expect(RECORD.begins, REGENERATE).toHaveLength(AVATARS_FILM_PARTS.length);
    expect(RECORD.begins[0]).toBe(0);
    RECORD.begins.forEach((at, i) => {
      expect(at).toBeLessThan(RECORD.seconds);
      if (i > 0) expect(at).toBeGreaterThan(RECORD.begins[i - 1] + 3);
      // the part is named from its first picture to its last
      const until = RECORD.begins[i + 1] ?? RECORD.seconds;
      expect(partAt(RECORD.begins, at)).toBe(AVATARS_FILM_PARTS[i]);
      expect(partAt(RECORD.begins, until - 0.01)).toBe(AVATARS_FILM_PARTS[i]);
    });
  });

  it.each(languages)('has the words of every part in %s', language => {
    const { landing } = JSON.parse(
      readFileSync(join(ROOT, 'locales', language, 'translation.json'), 'utf8')
    ) as { landing: { chapters: { c13: { parts: Record<string, Record<string, string>> } } } };
    const { parts } = landing.chapters.c13;
    expect(Object.keys(parts)).toEqual([...AVATARS_FILM_PARTS]);
    for (const part of AVATARS_FILM_PARTS) {
      expect(parts[part].title, part).toBeTruthy();
      expect(parts[part].line, part).toBeTruthy();
    }
    // how many there are is counted, never written
    expect(parts.everyone.line).toContain('{{count}}');
  });
});
