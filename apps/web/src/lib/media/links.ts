/**
 * The public pages the Media section links to.
 *
 * TMDB's film page is part of its attribution: a film shown from its catalogue
 * points back to it.
 */

const TMDB_FILM_PAGE = 'https://www.themoviedb.org/movie/';

/** TMDB's public page of a film. */
export function tmdbFilmUrl(tmdbId: number): string {
  return `${TMDB_FILM_PAGE}${tmdbId}`;
}

/** TMDB's home, named by the attribution notice. */
export const TMDB_HOME = 'https://www.themoviedb.org/';

/** TMDB's « alt short » logo, its own file vendored unchanged (NOTICE.md). */
export const TMDB_LOGO = '/media/tmdb-logo.svg';
