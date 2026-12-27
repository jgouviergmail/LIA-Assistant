/**
 * The landing's film of the 3D avatars (owner request 2026-12-20: « on le mettra pour la landing
 * en illustration d'un nouveau chapitre sur les animations dans LIA »).
 *
 * The film is the application's own companions, drawn picture by picture from the published models
 * (`e2e/capture/avatars-film`, run by `node e2e/capture/avatars-film/render.mjs`): BIP's little
 * theatre, each companion in a scene of its own, then the whole company. Not a word is drawn in it,
 * so ONE film serves the six languages and the page says what is played, part by part. This module
 * is the one place that spells its files and its parts; the component and the guard read it.
 */

/** Where the film, its poster and its record live, as a public path. */
export const AVATARS_FILM_DIRECTORY = '/landing/avatars';

/** The record the renderer writes beside the film. */
export const AVATARS_FILM_MANIFEST = `${AVATARS_FILM_DIRECTORY}/avatars-film.json`;

/** What the frame claims before the first picture arrives. */
export const AVATARS_FILM_SIZE = { width: 1280, height: 720 } as const;

/** The parts of the film, in order: each has its title and its line in the six languages
 * (`landing.chapters.c13.parts`). */
export const AVATARS_FILM_PARTS = [
  'itch',
  'coffee',
  'barbell',
  'caught',
  'glass',
  'battery',
  'message',
  'rewind',
  'bowtie',
  'thirsty',
  'triumphs',
  'arrives',
  'downpour',
  'carousel',
  'saver',
  'everyone',
] as const;
export type FilmPart = (typeof AVATARS_FILM_PARTS)[number];

/** What the renderer recorded: the revision of each file, and when each part begins. */
export interface AvatarsFilmRecord {
  readonly seconds: number;
  readonly webm: string;
  readonly mp4: string;
  readonly poster: string;
  /** In seconds, as `AVATARS_FILM_PARTS` is ordered. */
  readonly begins: readonly number[];
}

/**
 * Public path of one of the film's files, without its revision.
 *
 * @param kind - The film in one of its two encodings, or its poster.
 * @returns The file's path under `public/`.
 */
export function avatarsFilmPath(kind: 'webm' | 'mp4' | 'poster'): string {
  return `${AVATARS_FILM_DIRECTORY}/avatars-film.${kind === 'poster' ? 'webp' : kind}`;
}

/**
 * The addresses the page names, each carrying its file's revision.
 *
 * @param record - What the renderer recorded.
 * @returns The poster, then the two encodings, the smaller first.
 */
export function avatarsFilmSources(record: Pick<AvatarsFilmRecord, 'webm' | 'mp4' | 'poster'>): {
  poster: string;
  webm: string;
  mp4: string;
} {
  const address = (kind: 'webm' | 'mp4' | 'poster') => `${avatarsFilmPath(kind)}?v=${record[kind]}`;
  return { poster: address('poster'), webm: address('webm'), mp4: address('mp4') };
}

/**
 * The part on screen at an instant of the film.
 *
 * @param begins - When each part begins, in seconds.
 * @param at - The instant, in seconds.
 * @returns The part being played; the first one before the film begins.
 */
export function partAt(begins: readonly number[], at: number): FilmPart {
  let part: FilmPart = AVATARS_FILM_PARTS[0];
  AVATARS_FILM_PARTS.forEach((name, i) => {
    if (begins[i] !== undefined && at >= begins[i]) part = name;
  });
  return part;
}
