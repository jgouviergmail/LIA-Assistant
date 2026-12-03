/**
 * The Media API's answers, built whole from a few overrides (the shapes of
 * `types/media.ts`, held to the backend by `test_media_frontend_sync.py`).
 */
import type {
  CinemaFilm,
  CinemaFilmDetail,
  CinemaPage,
  FilmAirings,
  MediaPreferences,
  TvAiring,
  TvBroadcast,
  TvBroadcastDetail,
  TvChannel,
  TvChannelSchedule,
  TvGuide,
  Watchlist,
  WatchlistIds,
  WatchlistItem,
} from '@/types/media';

export function channel(overrides: Partial<TvChannel> = {}): TvChannel {
  return { source_id: 'TF1.fr', name: 'TF1', logo_url: null, rank: 1, ...overrides };
}

export function broadcast(overrides: Partial<TvBroadcast> = {}): TvBroadcast {
  return {
    channel_id: 'TF1.fr',
    start_at: '2026-11-26T20:10:00Z',
    stop_at: '2026-11-26T22:00:00Z',
    title: 'Le Grand Film',
    subtitle: null,
    synopsis: 'Un homme revient dans la ville de son enfance.',
    synopsis_cut: false,
    categories: ['Film'],
    genre: 'movie',
    image_url: null,
    age_rating: null,
    rating: null,
    star_rating: null,
    season: null,
    episode: null,
    year: 2020,
    countries: [],
    is_new: false,
    is_rerun: false,
    has_subtitles: false,
    audio_described: false,
    film: null,
    ...overrides,
  };
}

export function schedule(
  overrides: Partial<TvChannelSchedule> = {},
  of: Partial<TvChannel> = {}
): TvChannelSchedule {
  const owner = channel(of);
  return {
    channel: owner,
    broadcasts: [broadcast({ channel_id: owner.source_id })],
    following: null,
    ...overrides,
  };
}

export function guide(overrides: Partial<TvGuide> = {}): TvGuide {
  return {
    country: 'FR',
    zone: 'Europe/Paris',
    view: 'prime',
    state: 'ready',
    day: '2026-11-26',
    days: ['2026-11-26', '2026-11-27', '2026-11-28'],
    window_start: '2026-11-26T17:00:00Z',
    window_end: '2026-11-27T00:00:00Z',
    now: '2026-11-26T20:30:00Z',
    channels: [schedule()],
    total_channels: 1,
    offset: 0,
    limit: 20,
    genres_available: true,
    source: { name: 'epg.pw', url: 'https://epg.pw/' },
    ...overrides,
  };
}

export function broadcastDetail(overrides: Partial<TvBroadcastDetail> = {}): TvBroadcastDetail {
  return {
    broadcast: broadcast(),
    channel: channel(),
    description: 'Un homme revient dans la ville de son enfance pour comprendre.',
    credits: { director: ['Jane Doe'], actor: ['John Roe', 'Ann Poe'] },
    language: 'fr',
    ...overrides,
  };
}

export function preferences(overrides: Partial<MediaPreferences> = {}): MediaPreferences {
  return {
    country: 'FR',
    country_chosen: null,
    tv_view: 'prime',
    cinema_view: 'all',
    favorite_channels: [],
    favorite_channels_max: 40,
    countries: [{ code: 'FR', zone: 'Europe/Paris' }],
    reminder_lead_minutes: 5,
    reminder_lead_minutes_max: 120,
    airing_alerts: false,
    airing_alert_lead_hours: 12,
    airing_alert_lead_hours_min: 1,
    airing_alert_lead_hours_max: 48,
    airing_alert_start_hour: 8,
    airing_alert_end_hour: 22,
    favorite_tv_genres: [],
    favorite_cinema_genres: [],
    favorite_cinema_genres_max: 30,
    stream_view: 'all',
    stream_kind: null,
    favorite_stream_platforms: [],
    favorite_stream_movie_genres: [],
    favorite_stream_tv_genres: [],
    favorite_stream_genres_max: 30,
    favorite_stream_platforms_max: 8,
    ...overrides,
  };
}

export function film(overrides: Partial<CinemaFilm> = {}): CinemaFilm {
  return {
    tmdb_id: 7,
    title: 'Le Film',
    original_title: 'The Film',
    original_language: 'en',
    release_date: '2026-11-25',
    overview: 'Une histoire.',
    genre_ids: [18],
    vote_average: 7.4,
    vote_count: 1234,
    poster_url: null,
    backdrop_url: null,
    ...overrides,
  };
}

export function cinemaPage(overrides: Partial<CinemaPage> = {}): CinemaPage {
  return {
    country: 'FR',
    view: 'all',
    state: 'ready',
    unavailable_reason: null,
    today: '2026-11-26',
    week_start: '2026-11-25',
    week_end: '2026-12-01',
    items: [film()],
    total: 1,
    offset: 0,
    limit: 40,
    complete: true,
    origin: null,
    origin_unread: 0,
    ...overrides,
  };
}

export function filmDetail(overrides: Partial<CinemaFilmDetail> = {}): CinemaFilmDetail {
  return {
    film: film(),
    overview_language: null,
    runtime_minutes: 125,
    genres: ['Drame'],
    tagline: null,
    regional_release: '2026-11-25',
    regional_release_kind: 'theatrical',
    certification: null,
    directors: [{ name: 'Jane Doe', role: null, photo_url: null }],
    producers: [{ name: 'Ann Poe', role: null, photo_url: null }],
    origin_countries: ['FR', 'BE'],
    cast: [{ name: 'John Roe', role: 'Paul', photo_url: null }],
    trailer: {
      url: 'https://www.youtube.com/watch?v=abc',
      name: 'Bande-annonce',
      kind: 'Trailer',
      language: 'fr',
      official: true,
    },
    ...overrides,
  };
}

export function airing(overrides: Partial<TvAiring> = {}): TvAiring {
  return {
    channel: channel({ source_id: 'Arte.fr', name: 'Arte' }),
    broadcast: broadcast({
      channel_id: 'Arte.fr',
      title: 'Le Grand Film',
      genre: 'movie',
      start_at: '2026-11-28T19:55:00+00:00',
      stop_at: '2026-11-28T21:55:00+00:00',
    }),
    ...overrides,
  };
}

export function filmAirings(overrides: Partial<FilmAirings> = {}): FilmAirings {
  return {
    tmdb_id: 603,
    country: 'FR',
    zone: 'Europe/Paris',
    airings: [airing()],
    total: 1,
    covered_until: '2026-12-03T23:00:00+00:00',
    ...overrides,
  };
}

export function watchlistItem(overrides: Partial<WatchlistItem> = {}): WatchlistItem {
  return {
    tmdb_id: 603,
    title: 'Le Grand Film',
    original_title: null,
    release_date: '2024-02-28',
    poster_url: '/api/v1/media/images/tmdb-w342-poster.jpg',
    added_at: '2026-11-20T18:00:00+00:00',
    next_airing: airing(),
    airings_total: 1,
    ...overrides,
  };
}

export function watchlist(overrides: Partial<Watchlist> = {}): Watchlist {
  const items = overrides.items ?? [watchlistItem()];
  return {
    items,
    total: items.length,
    offset: 0,
    limit: 24,
    country: 'FR',
    zone: 'Europe/Paris',
    covered_until: '2026-12-03T23:00:00+00:00',
    watchlist_max: 200,
    ...overrides,
  };
}

export function watchlistIds(overrides: Partial<WatchlistIds> = {}): WatchlistIds {
  return { tmdb_ids: [], watchlist_max: 200, ...overrides };
}
