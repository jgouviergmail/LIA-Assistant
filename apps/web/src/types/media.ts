/**
 * The Media section's API shapes (`/media/*`, `domains/media/schemas.py`).
 *
 * Every vocabulary tuple below is the backend's values; a backend test
 * (`tests/unit/domains/media/test_media_frontend_sync.py`) holds them equal.
 * Every instant is an ISO 8601 string with its offset; every image a path the
 * app resolves against the API origin (`apiResourceUrl`).
 */

import type { LLMUsage } from '@/types/llm-usage';
import type { StreamPreferences, StreamTonight } from '@/types/media-stream';

export const TV_VIEWS = ['live', 'day', 'prime', 'late', 'tomorrow', 'grid'] as const;
export type TvView = (typeof TV_VIEWS)[number];

export const CINEMA_VIEWS = [
  'all',
  'this_week',
  'still_showing',
  'upcoming',
  'best_rated',
  'gems',
] as const;
export type CinemaView = (typeof CINEMA_VIEWS)[number];

/**
 * The cinema tab's views: the server's six and the person's own list, which the page
 * reads elsewhere (`/media/watchlist`) and no default view of the settings names.
 */
export const CINEMA_TAB_VIEWS = [...CINEMA_VIEWS, 'watchlist'] as const;
export type CinemaTabView = (typeof CINEMA_TAB_VIEWS)[number];

export const TV_GENRES = [
  'movie',
  'tv_movie',
  'series',
  'documentary',
  'news',
  'sport',
  'kids',
  'entertainment',
  'magazine',
  'music',
  'reality',
  'culture',
  'adult',
  'other',
] as const;
export type TvGenre = (typeof TV_GENRES)[number];

export const TIME_SLICES = [
  'morning',
  'midday',
  'afternoon',
  'early_evening',
  'evening',
  'night',
] as const;
export type TimeSlice = (typeof TIME_SLICES)[number];

/** The credit roles a broadcast keeps (`xmltv_parser.CREDIT_ROLES`), in the order shown. */
export const CREDIT_ROLES = [
  'director',
  'actor',
  'presenter',
  'guest',
  'writer',
  'producer',
] as const;
export type CreditRole = (typeof CREDIT_ROLES)[number];

/**
 * The frames a guide's picture is drawn for (`MEDIA_IMAGE_VARIANTS` of the API, held equal
 * by a backend test): a card's picture, a broadcast's page, a channel's logo. The server
 * composes the picture for the frame it is asked by name; every still frame is 16:9, so a
 * still is seen whole and a poster whole over its own blurred fill.
 */
export const MEDIA_IMAGE_VARIANTS = ['row', 'hero', 'logo'] as const;
export type MediaImageVariant = (typeof MEDIA_IMAGE_VARIANTS)[number];

export type GuideState = 'ready' | 'preparing' | 'unavailable';
export type CinemaState = 'ready' | 'unavailable';

/** Where tonight's broadcasts come from (`media/schemas.py` `TonightPool`). */
export const TONIGHT_POOLS = ['favorites', 'main'] as const;
export type TonightPool = (typeof TONIGHT_POOLS)[number];
/**
 * What tonight's cinema pick says (`CinemaPickState`): a film, nothing showing, could not look,
 * or not served here (the instance's TMDB switched off or keyless: nothing was opened).
 */
export const CINEMA_PICK_STATES = ['used', 'empty', 'unavailable', 'disabled'] as const;
export type CinemaPickState = (typeof CINEMA_PICK_STATES)[number];
/** Why tonight's kept films show what they show (`KeptState`). */
export const KEPT_STATES = ['used', 'empty', 'unavailable', 'nothing_kept'] as const;
export type KeptState = (typeof KEPT_STATES)[number];

export interface SourceAttribution {
  name: string;
  url: string;
}

export interface TvChannel {
  source_id: string;
  name: string;
  logo_url: string | null;
  rank: number | null;
}

export interface TvFilmMatch {
  tmdb_id: number;
  title: string | null;
  year: number | null;
  vote_average: number | null;
  vote_count: number;
  poster_url: string | null;
}

export interface TvBroadcastBrief {
  title: string;
  start_at: string;
  stop_at: string;
  genre: TvGenre;
}

export interface TvBroadcast {
  channel_id: string;
  start_at: string;
  stop_at: string;
  title: string;
  subtitle: string | null;
  synopsis: string | null;
  synopsis_cut: boolean;
  categories: string[];
  genre: TvGenre;
  image_url: string | null;
  age_rating: number | null;
  rating: string | null;
  star_rating: string | null;
  season: number | null;
  episode: number | null;
  year: number | null;
  countries: string[];
  is_new: boolean;
  is_rerun: boolean;
  has_subtitles: boolean;
  audio_described: boolean;
  film: TvFilmMatch | null;
}

/** A broadcast is named by its channel and its start (stable across refreshes). */
export interface BroadcastRef {
  /** The channel's source id. */
  channel: string;
  /** When it starts, ISO 8601 with its offset. */
  start: string;
}

export interface TvBroadcastDetail {
  broadcast: TvBroadcast;
  channel: TvChannel;
  description: string | null;
  credits: Partial<Record<CreditRole, string[]>>;
  /** ISO 639-1 code of the language the guide writes its descriptions in. */
  language: string;
}

export interface TvChannelSchedule {
  channel: TvChannel;
  broadcasts: TvBroadcast[];
  following: TvBroadcastBrief | null;
}

export interface TvGuide {
  country: string;
  zone: string | null;
  view: TvView;
  state: GuideState;
  day: string;
  /** The TV days the guide covers from today on (ISO dates), each one a read may ask for. */
  days: string[];
  window_start: string;
  window_end: string;
  now: string;
  channels: TvChannelSchedule[];
  total_channels: number;
  offset: number;
  limit: number;
  genres_available: boolean;
  source: SourceAttribution | null;
}

export interface TvChannels {
  country: string;
  zone: string | null;
  state: GuideState;
  channels: TvChannel[];
  source: SourceAttribution | null;
}

export interface CinemaFilm {
  tmdb_id: number;
  title: string;
  original_title: string | null;
  original_language: string | null;
  release_date: string | null;
  overview: string | null;
  genre_ids: number[];
  vote_average: number | null;
  vote_count: number;
  poster_url: string | null;
  backdrop_url: string | null;
}

/**
 * Where the cinema's films can be narrowed to (`cinema_origins.CinemaOrigin`): the countries a
 * person asks for, in the order offered — « qc » is Québec, a Canadian film in French…
 */
export const CINEMA_ORIGIN_COUNTRIES = [
  'us',
  'fr',
  'gb',
  'ca',
  'qc',
  'cn',
  'kr',
  'jp',
  'in',
  'ru',
  'it',
  'es',
  'de',
] as const;
/** …and the parts of the world, for a wider cut. */
export const CINEMA_ORIGIN_AREAS = [
  'europe',
  'north_america',
  'latin_america',
  'asia',
  'africa',
  'oceania',
] as const;
export type CinemaOrigin =
  | (typeof CINEMA_ORIGIN_COUNTRIES)[number]
  | (typeof CINEMA_ORIGIN_AREAS)[number];

/** What narrows a view of the cinema: genres (any of them) and one origin. */
export interface CinemaCut {
  genres: readonly number[];
  origin: CinemaOrigin | null;
}

export interface CinemaSearch {
  country: string;
  items: CinemaFilm[];
  total: number;
  truncated: boolean;
}

export interface CinemaPage {
  country: string;
  view: CinemaView;
  state: CinemaState;
  unavailable_reason: string | null;
  today: string | null;
  week_start: string | null;
  week_end: string | null;
  items: CinemaFilm[];
  total: number;
  offset: number;
  limit: number;
  complete: boolean;
  /** The origin the view is narrowed to, when it is. */
  origin: CinemaOrigin | null;
  /** Films left out of the origin's cut because their origin could not be read. */
  origin_unread: number;
}

export interface CinemaPerson {
  name: string;
  role: string | null;
  photo_url: string | null;
}

export interface CinemaTrailer {
  url: string;
  name: string | null;
  kind: 'Trailer' | 'Teaser';
  language: string | null;
  official: boolean;
}

export interface CinemaFilmDetail {
  film: CinemaFilm;
  overview_language: string | null;
  runtime_minutes: number | null;
  genres: string[];
  tagline: string | null;
  regional_release: string | null;
  regional_release_kind: 'limited' | 'theatrical' | null;
  certification: string | null;
  directors: CinemaPerson[];
  producers: CinemaPerson[];
  /** ISO 3166-1 codes of the countries the film comes from, TMDB's order. */
  origin_countries: string[];
  cast: CinemaPerson[];
  trailer: CinemaTrailer | null;
}

export interface CinemaGenre {
  id: number;
  name: string;
}

/** One upcoming broadcast of a film, with the channel that airs it. */
export interface TvAiring {
  channel: TvChannel;
  broadcast: TvBroadcast;
}

/** Where to see a film on TV: its first upcoming broadcasts in a country's guide. */
export interface FilmAirings {
  tmdb_id: number;
  country: string;
  zone: string | null;
  airings: TvAiring[];
  /**
   * Exact; `null` when it is not known (the guide was not read, or is still identifying
   * its films): « not known », never « nowhere ».
   */
  total: number | null;
  /** Where the guide's days end: none listed means none before; `null` when not read. */
  covered_until: string | null;
}

/** A film the person keeps to watch, as their list shows it. */
export interface WatchlistItem {
  tmdb_id: number;
  title: string;
  original_title: string | null;
  release_date: string | null;
  poster_url: string | null;
  added_at: string;
  next_airing: TvAiring | null;
  /** Exact; `null` when the guide was not read. */
  airings_total: number | null;
}

/** A page of the list, newest first, with its exact total and the ceiling it is held to. */
export interface Watchlist {
  items: WatchlistItem[];
  total: number;
  offset: number;
  limit: number;
  country: string;
  /** That guide's zone: its broadcasts' hours are on it. */
  zone: string | null;
  /** Where that guide's days end, when it was read: « not on TV » means before. */
  covered_until: string | null;
  watchlist_max: number;
}

/** Every film kept (its TMDB ids), and the ceiling a keep is held to. */
export interface WatchlistIds {
  tmdb_ids: number[];
  watchlist_max: number;
}

export interface MediaCountry {
  code: string;
  zone: string;
}

export interface MediaPreferences extends StreamPreferences {
  country: string;
  country_chosen: string | null;
  tv_view: TvView;
  cinema_view: CinemaView;
  favorite_channels: string[];
  /** How many favourite channels a change may hold (the API refuses more). */
  favorite_channels_max: number;
  countries: MediaCountry[];
  /** How long before a broadcast « Remind me » rings: the person's own, else the instance's. */
  reminder_lead_minutes: number;
  /** The longest lead a change may ask for (the API refuses more). */
  reminder_lead_minutes_max: number;
  /** Whether the person is told when a film of their list airs (lot I). */
  airing_alerts: boolean;
  /** How far ahead an airing is told: the person's own, else the instance's. */
  airing_alert_lead_hours: number;
  /** The bounds a change of the lead is held to (the shortest is the sweep's step). */
  airing_alert_lead_hours_min: number;
  airing_alert_lead_hours_max: number;
  /** The person's own hours an airing may be told in: from this one… */
  airing_alert_start_hour: number;
  /** …until this one, exclusive (the window may wrap midnight). */
  airing_alert_end_hour: number;
  /** The TV genres the person prefers, in their order. */
  favorite_tv_genres: TvGenre[];
  /** The cinema genres the person prefers (TMDB ids), in their order. */
  favorite_cinema_genres: number[];
  favorite_cinema_genres_max: number;
}

/** A change of the choices: an absent field is kept, `country: null` follows the language. */
export interface MediaPreferencesChange extends Partial<
  Omit<StreamPreferences, 'favorite_stream_genres_max' | 'favorite_stream_platforms_max'>
> {
  country?: string | null;
  tv_view?: TvView;
  cinema_view?: CinemaView;
  favorite_channels?: string[];
  airing_alerts?: boolean;
  /** `null` follows the instance's again. */
  airing_alert_lead_hours?: number | null;
  /** The two hours are sent together: a window is its two hours. */
  airing_alert_start_hour?: number | null;
  airing_alert_end_hour?: number | null;
  reminder_lead_minutes?: number | null;
  favorite_tv_genres?: TvGenre[];
  favorite_cinema_genres?: number[];
}

// --- the section's AI (lot H) ---------------------------------------------------------

/** What a click cost now, or that it was served from what was kept (`domains/media/ai`). */
export interface MediaAiCosted {
  usage: LLMUsage | null;
  held: boolean;
  replayed?: boolean;
  costKnown?: boolean;
}

export interface TonightBroadcastPick {
  broadcast: TvBroadcast;
  channel: TvChannel;
  reason: string | null;
}

export interface TonightFilmPick {
  film: CinemaFilm;
  reason: string | null;
}

/** Tonight's picks, chosen by rule; only their reasons are written by a model. */
export interface TonightAnswer {
  /** Absent in receipts created before Stream was introduced. */
  stream?: StreamTonight;
  country: string;
  zone: string | null;
  day: string | null;
  guide_state: GuideState;
  /** Where the broadcasts come from: the person's channels, or the main ones. */
  pool: TonightPool | null;
  broadcasts: TonightBroadcastPick[];
  /** Whether the cinema was read (`used`), had nothing (`empty`) or could not be read. */
  cinema_state: CinemaPickState;
  film: TonightFilmPick | null;
}

export interface TonightResponse extends MediaAiCosted {
  answer: TonightAnswer;
}

export type MediaSearchTab = 'tv' | 'cinema' | 'stream';

/** The longest words a search in plain words takes (`MEDIA_AI_SEARCH_MAX_CHARS`). */
export const MEDIA_AI_SEARCH_MAX_CHARS = 200;

export interface SearchChannel {
  source_id: string;
  name: string;
}

/** The guide's own filters, read from the person's words. */
export interface TvSearchFilters {
  view: TvView | null;
  day: string | null;
  genres: TvGenre[];
  slices: TimeSlice[];
  channels: SearchChannel[];
  search: string | null;
}

/** The cinema's own filters, read from the person's words. */
export interface CinemaSearchFilters {
  view: CinemaTabView | null;
  genres: number[];
  origin: CinemaOrigin | null;
}

export interface SearchAnswer {
  tab: MediaSearchTab;
  tv: TvSearchFilters | null;
  cinema: CinemaSearchFilters | null;
  stream?: StreamSearchFilters | null;
  /** How many values the words named that nothing on the page matched. */
  unmatched: number;
}

export interface SearchResponse extends MediaAiCosted {
  answer: SearchAnswer;
}

/** A work as a click names it: a film by its TMDB id, or a broadcast by its channel and start. */
export type MediaWorkRef = (
  | { film: number }
  | { channel: string; start: string }
  | { work: import('./media-stream').WorkRef }
) & { country?: string };

export interface StreamSearchFilters {
  view: import('./media-stream').StreamView | null;
  kind: import('./media-stream').WorkKind | null;
  platform: import('./media-stream').StreamPlatform | null;
  genres: import('./media-stream').WorkRef[];
  origin: CinemaOrigin | null;
  title_words: string | null;
}

/** One thing a specialised page says of a work, held to its own words (2026-12-05). */
export interface WhyCited {
  text: string;
  /** Its page's number among the answer's `sources`. */
  page: number;
  quote: string;
}

/** A page of a specialised site the brief cites. */
export interface WhySource {
  number: number;
  site: string;
  kind: 'critic' | 'aggregator' | 'reference';
  url: string;
  title: string;
  /** Whether the page itself was read, or only what a search showed of it. */
  read: 'page' | 'excerpt';
}

/** One of a maker's other works, as TMDB lists it. */
export interface WhyCareerWork {
  kind: 'movie' | 'tv';
  tmdb_id: number;
  title: string;
  year: number | null;
  rating: number | null;
  votes: number | null;
  role: 'director' | 'creator';
}

/** A director's (or a series creator's) other works, from TMDB. */
export interface WhyCareer {
  tmdb_id: number;
  name: string;
  role: 'director' | 'creator';
  works: WhyCareerWork[];
  /** Every other work they directed or created: the list shows the most noted. */
  works_total: number;
}

/** Why watch it: compiled from critics and references, never the synopsis again. */
export interface WhyAnswer {
  brief: string;
  reception?: WhyCited[];
  anecdotes?: WhyCited[];
  career?: string;
  careers?: WhyCareer[];
  tips?: string[];
  sources?: WhySource[];
  research?: 'used' | 'empty' | 'unavailable' | 'disabled' | null;
}

export interface WhyResponse extends MediaAiCosted {
  answer: WhyAnswer;
}

export interface TranslationResponse extends MediaAiCosted {
  answer: { text: string; source_language: string };
}
