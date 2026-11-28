/**
 * The Media section's reads and its one write (`/media/*`, `domains/media/router.py`).
 *
 * A guide or cinema read that names no view and no country gets the person's own
 * (their saved choices, else their language's country): the server decides the
 * default, so the page never guesses it. A guide page is one request per slice of
 * channels; a longer list is several slices, each its own read.
 */
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import type {
  BroadcastRef,
  CinemaFilmDetail,
  CinemaGenre,
  CinemaCut,
  CinemaPage,
  CinemaView,
  FilmAirings,
  MediaPreferences,
  MediaPreferencesChange,
  TimeSlice,
  TvBroadcastDetail,
  TvGenre,
  TvChannels,
  TvGuide,
  TvView,
  Watchlist,
  WatchlistIds,
  WatchlistItem,
} from '@/types/media';

/** What a guide read asks; `view: null` is the person's default view. */
export interface TvGuideFilters {
  view: TvView | null;
  day: string | null;
  genres: readonly TvGenre[];
  slices: readonly TimeSlice[];
  channels: readonly string[];
  search: string;
}

/** The views a day can be chosen for (live and tomorrow name their own day). */
export const DAY_VIEWS: ReadonlySet<TvView> = new Set<TvView>(['day', 'prime', 'late', 'grid']);

/**
 * The views reading a whole TV day (`tv_windows.query_window`): their moments of the
 * day can be chosen. What airs now and an evening part are already one moment.
 */
export const SLICE_VIEWS: ReadonlySet<TvView> = new Set<TvView>(['day', 'tomorrow', 'grid']);

/** The views holding one or two broadcasts a channel, drawn with their picture. */
export const RICH_VIEWS: ReadonlySet<TvView> = new Set<TvView>(['live', 'prime', 'late']);

/** A list parameter in a fixed order: the order chips were pressed in names no other request. */
function listParam<T extends string>(values: readonly T[]): readonly T[] | undefined {
  return values.length > 0 ? [...values].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0)) : undefined;
}

/**
 * The guide's parameters, holding only what the asked view reads, so that a request
 * is named the same whatever was chosen before.
 */
export function guideParams(filters: TvGuideFilters, offset: number) {
  const view = filters.view;
  const dayApplies = view === null || DAY_VIEWS.has(view);
  const slicesApply = view === null || SLICE_VIEWS.has(view);
  return {
    view: view ?? undefined,
    day: dayApplies ? (filters.day ?? undefined) : undefined,
    genres: listParam(filters.genres),
    slices: slicesApply ? listParam(filters.slices) : undefined,
    channels: listParam(filters.channels),
    q: filters.search.trim() || undefined,
    offset: offset > 0 ? offset : undefined,
  };
}

export function useTvGuide(filters: TvGuideFilters, offset: number, enabled = true) {
  return useApiQuery<TvGuide>('/media/tv/guide', {
    componentName: 'MediaTvGuide',
    enabled,
    params: guideParams(filters, offset),
  });
}

/**
 * The channels of a country, main ones first (the settings' list to add from). The
 * country is named, so that a change of country is a new read, never the old list kept.
 */
export function useTvChannels(country: string, enabled = true) {
  return useApiQuery<TvChannels>('/media/tv/channels', {
    componentName: 'MediaTvChannels',
    enabled,
    params: { country },
  });
}

export type { BroadcastRef };

export function useTvBroadcast(ref: BroadcastRef | null) {
  return useApiQuery<TvBroadcastDetail>('/media/tv/broadcast', {
    componentName: 'MediaTvBroadcast',
    enabled: ref !== null,
    params: ref ? { channel: ref.channel, start: ref.start } : undefined,
  });
}

export function useCinemaPage(
  view: CinemaView | null,
  cut: CinemaCut,
  offset: number,
  enabled = true
) {
  return useApiQuery<CinemaPage>('/media/cinema', {
    componentName: 'MediaCinema',
    enabled,
    params: {
      view: view ?? undefined,
      genres: cut.genres.length > 0 ? [...cut.genres].sort((a, b) => a - b) : undefined,
      origin: cut.origin ?? undefined,
      offset: offset > 0 ? offset : undefined,
    },
  });
}

export function useFilmDetail(tmdbId: number | null) {
  return useApiQuery<CinemaFilmDetail>(`/media/cinema/films/${tmdbId ?? 0}`, {
    componentName: 'MediaFilmDetail',
    enabled: tmdbId !== null,
  });
}

export function useCinemaGenres(enabled = true) {
  return useApiQuery<CinemaGenre[]>('/media/cinema/genres', {
    componentName: 'MediaCinemaGenres',
    enabled,
  });
}

export function useMediaPreferences(enabled = true) {
  return useApiQuery<MediaPreferences>('/media/preferences', {
    componentName: 'MediaPreferences',
    enabled,
  });
}

export function useSaveMediaPreferences() {
  return useApiMutation<MediaPreferencesChange, MediaPreferences>({
    method: 'PATCH',
    componentName: 'MediaPreferences',
  });
}

/** Where to see a film on TV, in the person's country's guide. */
export function useFilmAirings(tmdbId: number | null) {
  return useApiQuery<FilmAirings>(`/media/cinema/films/${tmdbId ?? 0}/airings`, {
    componentName: 'MediaFilmAirings',
    enabled: tmdbId !== null,
  });
}

/** How many films a page of the list holds: the page's choice, within the API's own bound. */
export const WATCHLIST_PAGE_SIZE = 24;

/**
 * A page of the films the person keeps. `version` re-reads it in place after a change of
 * the list (the writer's), so a film taken out leaves it and the total stays exact.
 */
export function useWatchlist(offset: number, version: number, enabled = true) {
  return useApiQuery<Watchlist>('/media/watchlist', {
    componentName: 'MediaWatchlist',
    enabled,
    params: { offset: offset > 0 ? offset : undefined, limit: WATCHLIST_PAGE_SIZE },
    refreshOn: [version],
  });
}

/** Every film kept: what each « To watch » says. */
export function useWatchlistIds(enabled = true) {
  return useApiQuery<WatchlistIds>('/media/watchlist/ids', {
    componentName: 'MediaWatchlistIds',
    enabled,
  });
}

export function useKeepFilm() {
  return useApiMutation<undefined, WatchlistItem>({
    method: 'PUT',
    componentName: 'MediaWatchlist',
  });
}

export function useDropFilm() {
  return useApiMutation<undefined, void>({ method: 'DELETE', componentName: 'MediaWatchlist' });
}
