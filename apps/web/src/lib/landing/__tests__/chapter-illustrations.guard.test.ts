/**
 * Every chapter of the landing, and « Beyond agents », has its infographic in every language of
 * the site, at every width, written from a recorded master (owner request 2026-12-05).
 *
 * The variants are files (`lib/landing/chapter-illustrations.ts`, ADR-330). Ways for them to rot
 * that nothing else would notice: a chapter or a language added without running
 * `scripts/build-chapter-illustrations.mjs` ships 404s; a master replaced without it keeps the old
 * picture under the old revision; a file left behind by a removed illustration ships for nothing.
 */

import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { CHAPTERS } from '@/components/landing/editorial/chapters-data';
import { languages } from '@/i18n/settings';

import {
  CHAPTER_ILLUSTRATION_IDS,
  CHAPTER_ILLUSTRATION_LANGUAGES,
  CHAPTER_ILLUSTRATION_WIDTHS,
  CHAPTER_ILLUSTRATIONS_DIRECTORY,
  CHAPTER_ILLUSTRATIONS_MANIFEST,
  chapterIllustrationLanguage,
  chapterIllustrationPath,
  chapterIllustrationSrcSet,
} from '../chapter-illustrations';

const PUBLIC_DIR = join(__dirname, '..', '..', '..', '..', 'public');
const onDisk = (publicPath: string): string =>
  join(PUBLIC_DIR, ...publicPath.split('/').filter(Boolean));
const REGENERATE = 'run: node apps/web/scripts/build-chapter-illustrations.mjs "<masters folder>"';

interface IllustrationsManifest {
  widths: number[];
  sources: Record<string, Record<string, { sha256: string }>>;
}

const MANIFEST: IllustrationsManifest = JSON.parse(
  readFileSync(onDisk(CHAPTER_ILLUSTRATIONS_MANIFEST), 'utf8')
);

describe('landing chapter illustrations', () => {
  it('illustrates every chapter and « Beyond agents », and nothing else', () => {
    // A chapter shown by a film of its own wears no infographic (the companion's, 2026-12-19).
    expect([...CHAPTER_ILLUSTRATION_IDS].sort()).toEqual(
      [...CHAPTERS.filter(chapter => !chapter.film).map(chapter => chapter.id), 'arguments'].sort()
    );
  });

  it('draws every language of the site', () => {
    expect([...CHAPTER_ILLUSTRATION_LANGUAGES].sort()).toEqual([...languages].sort());
    // A language the site does not draw reads the English pictures.
    expect(chapterIllustrationLanguage('pt')).toBe('en');
    expect(chapterIllustrationLanguage('zh')).toBe('zh');
  });

  it('has every width of every illustration in every language on disk', () => {
    const missing = CHAPTER_ILLUSTRATION_LANGUAGES.flatMap(language =>
      CHAPTER_ILLUSTRATION_IDS.flatMap(id =>
        CHAPTER_ILLUSTRATION_WIDTHS.map(width => chapterIllustrationPath(id, language, width))
      )
    ).filter(path => !existsSync(onDisk(path)));
    expect(missing, REGENERATE).toEqual([]);
  });

  it('records the master of each, and of nothing else', () => {
    expect(MANIFEST.widths).toEqual([...CHAPTER_ILLUSTRATION_WIDTHS]);
    expect(Object.keys(MANIFEST.sources).sort()).toEqual(
      [...CHAPTER_ILLUSTRATION_LANGUAGES].sort()
    );
    for (const language of CHAPTER_ILLUSTRATION_LANGUAGES) {
      const recorded = MANIFEST.sources[language];
      expect(Object.keys(recorded).sort(), REGENERATE).toEqual(
        [...CHAPTER_ILLUSTRATION_IDS].sort()
      );
      for (const id of CHAPTER_ILLUSTRATION_IDS) {
        expect(recorded[id].sha256, `${language}/${id}`).toMatch(/^[0-9a-f]{64}$/);
      }
    }
  });

  it('keeps no file no illustration names', () => {
    const named = new Set([
      'manifest.json',
      ...CHAPTER_ILLUSTRATION_LANGUAGES.flatMap(language =>
        CHAPTER_ILLUSTRATION_IDS.flatMap(id =>
          CHAPTER_ILLUSTRATION_WIDTHS.map(width =>
            chapterIllustrationPath(id, language, width).slice(
              CHAPTER_ILLUSTRATIONS_DIRECTORY.length + 1
            )
          )
        )
      ),
    ]);
    const root = onDisk(CHAPTER_ILLUSTRATIONS_DIRECTORY);
    const files = readdirSync(root, { withFileTypes: true }).flatMap(entry =>
      entry.isDirectory()
        ? readdirSync(join(root, entry.name)).map(name => `${entry.name}/${name}`)
        : [entry.name]
    );
    expect(
      files.filter(file => !named.has(file)),
      REGENERATE
    ).toEqual([]);
  });

  it('names every candidate with its width and its master s revision', () => {
    const sha256 = 'a'.repeat(64);
    expect(chapterIllustrationSrcSet('act', 'fr', sha256)).toBe(
      CHAPTER_ILLUSTRATION_WIDTHS.map(
        width => `/landing/chapters/fr/act-${width}.webp?v=${'a'.repeat(12)} ${width}w`
      ).join(', ')
    );
  });
});
