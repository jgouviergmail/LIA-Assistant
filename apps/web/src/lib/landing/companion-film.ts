/**
 * The landing's film of the companion's eyes (owner request 2026-12-19: the ESP32-S3 chapter
 * shows « l'ensemble des expressions et scènes du compagnon » as its picture).
 *
 * The film is the device's own engine, filmed frame by frame: every conversation state, every
 * gesture, every mood and every scene, its notices in the language of the page
 * (`devices/companion/tools/sim/render-video.mjs`, run by `render-video.ps1`). It is a file of the
 * repository, as the chapters' infographics are (ADR-330, amendment 2026-12-19): muted, it is never
 * the operator's video, which keeps the one `<video>` with sound. This module is the ONE place that
 * spells its directory, its languages, its file names and its size; the component and the guard
 * read it, and each address carries the first characters of its file's SHA-256, recorded by the
 * film's manifest.
 */

/** Where the films, their posters and their manifest live, as a public path. */
export const COMPANION_FILM_DIRECTORY = '/landing/companion';

/** The record the renderer writes beside the films. */
export const COMPANION_FILM_MANIFEST = `${COMPANION_FILM_DIRECTORY}/companion-eyes.json`;

/** The languages the device speaks its notices in: one film each (the guard holds them to the site's). */
export const COMPANION_FILM_LANGUAGES = ['fr', 'en', 'de', 'es', 'it', 'zh'] as const;

export type CompanionFilmLanguage = (typeof COMPANION_FILM_LANGUAGES)[number];

/** The screen's size: what the frame claims before the first picture arrives. */
export const COMPANION_FILM_SIZE = { width: 368, height: 448 } as const;

/** What the renderer recorded for one film: the revision of each of its files. */
export interface CompanionFilmRevisions {
  webm: string;
  mp4: string;
  poster: string;
}

/**
 * The film's language for a page's: its own, else English.
 *
 * @param lng - The page's language.
 * @returns The language its notices are written in.
 */
export function companionFilmLanguage(lng: string): CompanionFilmLanguage {
  return COMPANION_FILM_LANGUAGES.find(language => language === lng) ?? 'en';
}

/**
 * Public path of one of a film's files, without its revision.
 *
 * @param language - The language of its notices.
 * @param kind - The film in one of its two encodings, or its poster.
 * @returns The file's path under `public/`.
 */
export function companionFilmPath(
  language: CompanionFilmLanguage,
  kind: keyof CompanionFilmRevisions
): string {
  const extension = kind === 'poster' ? 'webp' : kind;
  return `${COMPANION_FILM_DIRECTORY}/companion-eyes.${language}.${extension}`;
}

/**
 * The addresses a page names for one film, each carrying its file's revision.
 *
 * @param language - The language of its notices.
 * @param revisions - What the renderer recorded for that film.
 * @returns The poster, then the two encodings, the smaller first.
 */
export function companionFilmSources(
  language: CompanionFilmLanguage,
  revisions: CompanionFilmRevisions
): { poster: string; webm: string; mp4: string } {
  const address = (kind: keyof CompanionFilmRevisions) =>
    `${companionFilmPath(language, kind)}?v=${revisions[kind]}`;
  return { poster: address('poster'), webm: address('webm'), mp4: address('mp4') };
}
