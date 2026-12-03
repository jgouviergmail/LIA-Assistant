/** Additive Media Stream contract. Provider numbers are unique only within their kind. */
import type { CinemaGenre, CinemaOrigin, CinemaTrailer } from './media';

export const WORK_KINDS = ['movie', 'tv'] as const;
/** Held equal to the owning API declarations by the Media contract guard. */
export const MEDIA_COUNTRY_CODES = ['FR', 'GB', 'DE', 'ES', 'IT', 'US', 'CN'] as const;
export const MEDIA_TMDB_ID_MAX = 2147483647;
/** Synchronized with the title-search HTTP bound by test_media_frontend_sync. */
export const MEDIA_FILM_SEARCH_MAX_CHARS = 100;
export type WorkKind = (typeof WORK_KINDS)[number];
export type WatchlistScope = 'cinema' | 'stream';
export interface WorkRef {
  kind: WorkKind;
  tmdb_id: number;
}
export const workKey = (ref: WorkRef): string => `${ref.kind}:${ref.tmdb_id}`;
export const STREAM_VIEWS = ['all', 'recent', 'best_rated', 'gems'] as const;
export type StreamView = (typeof STREAM_VIEWS)[number];
export type StreamTabView = StreamView | 'watchlist';
export const STREAM_TAB_VIEWS = [...STREAM_VIEWS, 'watchlist'] as const;
export const STREAM_PLATFORMS = [
  'netflix',
  'canal',
  'prime',
  'disney',
  'apple',
  'max',
  'arte',
  'france',
] as const;
export type StreamPlatform = (typeof STREAM_PLATFORMS)[number];
export type Monetization = 'flatrate' | 'free' | 'ads' | 'rent' | 'buy';
export interface PlatformOffer {
  platform: StreamPlatform;
  provider_ids: number[];
  monetizations: Monetization[];
}
export interface Observation {
  observed_at: string;
  expires_at: string;
}
export interface Availability extends Observation {
  ref: WorkRef;
  country: string;
  url: string | null;
  offers: {
    provider_id: number;
    monetization: Monetization;
    provider_name: string | null;
    logo_path: string | null;
  }[];
}
export interface WorkSnapshot {
  ref: WorkRef;
  title: string;
  original_title: string | null;
  release_date: string | null;
  poster_url: string | null;
}
export interface StreamWork extends WorkSnapshot {
  original_language: string | null;
  overview: string | null;
  overview_language: string | null;
  backdrop_url: string | null;
  genre_ids: number[];
  origin_countries: string[] | null;
  vote_average: number | null;
  vote_count: number | null;
  popularity: number | null;
  availability: Availability | null;
  supplemental: boolean;
  platforms: PlatformOffer[];
  provider_logos: ProviderLogo[];
}

export interface StreamTonightPick {
  work: StreamWork;
  source: 'kept' | 'selection';
  reason: string | null;
}
export const STREAM_TONIGHT_STATES = [
  'used',
  'empty',
  'not_prepared',
  'stale',
  'unavailable',
] as const;
export interface StreamTonight {
  state: (typeof STREAM_TONIGHT_STATES)[number];
  picks: StreamTonightPick[];
  complete: boolean;
  fresh_until: string | null;
}
/** What each selection applies, as the server enforces it: a screen states these, never its own. */
export interface StreamRules {
  recent_months: number;
  best_min_votes: number;
  gems_min_rating: number;
  gems_min_votes: number;
}
export interface StreamPage {
  generation: string;
  origin_revision: string | null;
  country: string;
  language: string;
  published_at: string;
  fresh_until: string | null;
  freshness: 'fresh' | 'stale';
  items: { work: StreamWork; platforms: PlatformOffer[] }[];
  offset: number;
  limit: number;
  total: number;
  origin_unread: number;
  failed_sources: string[];
  /** The page is the source's own listing of ONE platform, total included; else a selection. */
  catalogue_exhaustive: boolean;
  /** Works the source listed here that the page leaves out: their offers did not confirm it. */
  set_aside: number;
  /** The source lists more of the platform than `total`, which is what a page can reach. */
  catalogue_cut: boolean;
  rules: StreamRules;
}
export interface StreamRead {
  status: 'ready' | 'preparing' | 'deferred' | 'unavailable';
  reason: string | null;
  page: StreamPage | null;
  origin_generation: string | null;
  /** The platform catalogue window this read names: what « check again » reads again. */
  platform_window: string | null;
  server_now: string;
  retry_after_seconds: number | null;
  poll_max_seconds: number;
}
export interface StreamFilters {
  country: string;
  view: StreamView | null;
  kind: WorkKind | 'all' | null;
  platform: StreamPlatform | null;
  genres: readonly WorkRef[];
  origin: CinemaOrigin | null;
}
export interface StreamPagination {
  generation: string | null;
  origin_revision: string | null;
  offset: number;
}
export interface StreamPerson {
  name: string;
  role: string | null;
  photo_url: string | null;
}
export interface StreamDetail {
  work: StreamWork;
  genres: string[];
  tagline: string | null;
  certification: string | null;
  cast: StreamPerson[];
  directors: StreamPerson[];
  producers: StreamPerson[];
  creators: StreamPerson[];
  trailer: CinemaTrailer | null;
  runtime_minutes: number | null;
  episode_runtime_minutes: number | null;
  last_episode_runtime_minutes: number | null;
  seasons: number | null;
  episodes: number | null;
  availability_unavailable: boolean;
  server_now: string;
}
export interface StreamGenres {
  movie: CinemaGenre[];
  tv: CinemaGenre[];
}
export interface StreamPlatforms {
  country: string;
  platforms: {
    key: StreamPlatform;
    name: string;
    provider_ids: number[];
    monetizations: Monetization[];
    variants: { provider_id: number; name: string; logo_url: string | null }[];
  }[];
  sources: Record<WorkKind, 'used' | 'empty' | 'unavailable'>;
}
export interface BuildState {
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'deferred';
  attempt: string;
  epoch: string;
  reason: string | null;
  updated: number;
}
export interface StreamRefresh {
  state: BuildState | null;
  reason: 'authority_unavailable' | null;
  server_now: string;
}
export interface StreamSearch extends StreamRefresh {
  result: {
    works: StreamWork[];
    provider_totals: Partial<Record<WorkKind, number | null>>;
    examined: number;
    rejected: number;
    truncated: boolean;
    offer_failures: WorkRef[];
    failed_sources: WorkKind[];
  } | null;
  retry_after_seconds: number | null;
  poll_max_seconds: number;
}
export interface WorklistItem extends WorkSnapshot {
  added_at: string;
}
export interface Worklist {
  items: WorklistItem[];
  total: number;
  offset: number;
  limit: number;
}
export interface WorklistIds {
  refs: WorkRef[];
  total: number;
  maximum: number;
}
export interface ProviderLogo {
  provider_id: number;
  logo_url: string | null;
}
/** Where one kept work can be watched: `pending` asks again, `unknown` is a source refusal. */
export interface WorklistOffer {
  ref: WorkRef;
  state: 'known' | 'pending' | 'unknown';
  platforms: PlatformOffer[];
  provider_logos: ProviderLogo[];
  observed_at: string | null;
}
export interface WorklistOffers {
  country: string;
  items: WorklistOffer[];
  pending: number;
}
/** How a list of works is laid out: mixed, or under each platform offering them. */
export const STREAM_GROUPINGS = ['all', 'platform'] as const;
export type StreamGrouping = (typeof STREAM_GROUPINGS)[number];
export interface StreamPreferences {
  stream_view: StreamView;
  stream_kind: WorkKind | null;
  favorite_stream_platforms: StreamPlatform[];
  favorite_stream_movie_genres: number[];
  favorite_stream_tv_genres: number[];
  favorite_stream_genres_max: number;
  favorite_stream_platforms_max: number;
}
