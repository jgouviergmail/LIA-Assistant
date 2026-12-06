/**
 * The landing's chapter illustrations, as pre-generated static variants (ADR-330).
 *
 * Owner request 2026-12-05: each chapter of the landing, and « Beyond agents », is illustrated by
 * one infographic in the reader's language — the owner's masters, the words drawn in the picture.
 * They take the place of the application captures and product scenes the chapters showed.
 *
 * Nothing is resized at request time: `apps/web/scripts/build-chapter-illustrations.mjs` writes
 * every width of every illustration in every language as a WebP file, and records each master's
 * SHA-256 in a manifest, whose first characters every address carries (a master replaced under
 * the same name is a new address, never a stale picture at the edge). This module is the ONE
 * place that spells the ids, the languages, the widths, the file names and the `sizes`: the
 * generator loads it through Node's type stripping (so it imports nothing at run time), the
 * component and the guard read it.
 */

/** What an illustration illustrates: a chapter (its id), or the « Beyond agents » section. */
export const CHAPTER_ILLUSTRATION_IDS = [
  'tools',
  'act',
  'know',
  'anticipate',
  'control',
  'grow',
  'connect',
  'inform',
  'document',
  'practice',
  'world',
  'arguments',
] as const;

export type ChapterIllustrationId = (typeof CHAPTER_ILLUSTRATION_IDS)[number];

/** The landing's languages, each with its own pictures (the guard holds them to the app's). */
export const CHAPTER_ILLUSTRATION_LANGUAGES = ['fr', 'en', 'de', 'es', 'it', 'zh'] as const;

export type ChapterIllustrationLanguage = (typeof CHAPTER_ILLUSTRATION_LANGUAGES)[number];

/** Widths written for every illustration, smallest first (device pixels), never enlarged. */
export const CHAPTER_ILLUSTRATION_WIDTHS = [640, 1024, 1600] as const;

export type ChapterIllustrationWidth = (typeof CHAPTER_ILLUSTRATION_WIDTHS)[number];

/** The candidate the `<img>` names before the browser chooses one. */
export const CHAPTER_ILLUSTRATION_DEFAULT_WIDTH: ChapterIllustrationWidth = 1024;

/** The masters' size: what the `<img>` claims before any candidate arrives (no layout shift). */
export const CHAPTER_ILLUSTRATION_SIZE = { width: 1672, height: 941 } as const;

/** Where the variants and their manifest live, as a public path. */
export const CHAPTER_ILLUSTRATIONS_DIRECTORY = '/landing/chapters';

/** The generator's record of the master each illustration was written from. */
export const CHAPTER_ILLUSTRATIONS_MANIFEST = `${CHAPTER_ILLUSTRATIONS_DIRECTORY}/manifest.json`;

/**
 * Every illustration spans its section (owner, 2026-12-05: the chapters read in one column), a
 * chapter's as « Beyond agents »': the window's width, then `max-w-6xl` less the page's gutters.
 */
export const CHAPTER_ILLUSTRATION_SIZES = '(max-width: 1199px) 100vw, 1152px';

/** The characters of a master's SHA-256 its addresses carry. */
const REVISION_CHARS = 12;

/**
 * The pictures' language for a page's: its own, else English.
 *
 * @param lng - The page's language.
 * @returns The language the pictures are drawn in.
 */
export function chapterIllustrationLanguage(lng: string): ChapterIllustrationLanguage {
  return CHAPTER_ILLUSTRATION_LANGUAGES.find(language => language === lng) ?? 'en';
}

/**
 * Public path of one variant, without its revision.
 *
 * @param id - What it illustrates.
 * @param language - The language its words are drawn in.
 * @param width - Its width.
 * @returns The variant's path under `public/`.
 */
export function chapterIllustrationPath(
  id: ChapterIllustrationId,
  language: ChapterIllustrationLanguage,
  width: ChapterIllustrationWidth
): string {
  return `${CHAPTER_ILLUSTRATIONS_DIRECTORY}/${language}/${id}-${width}.webp`;
}

/**
 * The address of one variant, carrying its master's revision.
 *
 * @param id - What it illustrates.
 * @param language - The language its words are drawn in.
 * @param width - Its width.
 * @param sha256 - Its master's SHA-256, as the manifest records it.
 * @returns The address a page names.
 */
export function chapterIllustrationSrc(
  id: ChapterIllustrationId,
  language: ChapterIllustrationLanguage,
  width: ChapterIllustrationWidth,
  sha256: string
): string {
  return `${chapterIllustrationPath(id, language, width)}?v=${sha256.slice(0, REVISION_CHARS)}`;
}

/**
 * The `srcset` listing every variant with its width descriptor.
 *
 * @param id - What it illustrates.
 * @param language - The language its words are drawn in.
 * @param sha256 - Its master's SHA-256.
 * @returns The candidates, smallest first.
 */
export function chapterIllustrationSrcSet(
  id: ChapterIllustrationId,
  language: ChapterIllustrationLanguage,
  sha256: string
): string {
  return CHAPTER_ILLUSTRATION_WIDTHS.map(
    width => `${chapterIllustrationSrc(id, language, width, sha256)} ${width}w`
  ).join(', ');
}
