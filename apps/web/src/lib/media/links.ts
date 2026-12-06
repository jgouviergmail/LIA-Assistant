/**
 * The public pages the Media section links to.
 *
 * TMDB's film page is part of its attribution: a film shown from its catalogue
 * points back to it.
 */

const TMDB_FILM_PAGE = 'https://www.themoviedb.org/movie/';

/** TMDB's home, named by the attribution notice. */
export const TMDB_HOME = 'https://www.themoviedb.org/';

/** TMDB's public page of a film. */
export function tmdbFilmUrl(tmdbId: number): string {
  return `${TMDB_FILM_PAGE}${tmdbId}`;
}

/** TMDB's public page of a film or a series (« Why watch it », 2026-12-05). */
export function tmdbWorkUrl(kind: 'movie' | 'tv', tmdbId: number): string {
  return `${TMDB_HOME}${kind}/${tmdbId}`;
}

/** TMDB's public page of a person: a director, a series' creator. */
export function tmdbPersonUrl(tmdbId: number): string {
  return `${TMDB_HOME}person/${tmdbId}`;
}

/** TMDB's « alt short » logo, its own file vendored unchanged (NOTICE.md). */
export const TMDB_LOGO = '/media/tmdb-logo.svg';
