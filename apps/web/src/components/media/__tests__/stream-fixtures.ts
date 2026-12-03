/** Frozen regional facts, separate typed identities and a bounded catalogue. */
import type { StreamDetail, StreamRead, StreamWork, WorkKind } from '@/types/media-stream';

export function streamWork(kind: WorkKind = 'movie', own: Partial<StreamWork> = {}): StreamWork {
  const ref = { kind, tmdb_id: 42 };
  return {
    ref,
    title: kind === 'tv' ? 'Series Forty Two' : 'Film Forty Two',
    original_title: null,
    release_date: '2026-10-01',
    poster_url: null,
    backdrop_url: null,
    original_language: 'en',
    overview: 'A story.',
    overview_language: 'en',
    genre_ids: [18],
    origin_countries: ['FR'],
    vote_average: 8,
    vote_count: 600,
    popularity: 30,
    supplemental: false,
    availability: {
      ref,
      country: 'FR',
      observed_at: '2026-12-01T10:00:00Z',
      expires_at: '2026-12-01T13:00:00Z',
      offers: [
        { provider_id: 8, monetization: 'flatrate', provider_name: 'Netflix', logo_path: null },
      ],
      url: 'https://www.themoviedb.org/movie/42/watch?locale=FR',
    },
    platforms: [{ platform: 'netflix', provider_ids: [8], monetizations: ['flatrate'] }],
    provider_logos: [],
    ...own,
  };
}
export function streamRead(own: Partial<StreamRead> = {}): StreamRead {
  const works = [streamWork(), streamWork('tv')];
  return {
    status: 'ready',
    reason: null,
    origin_generation: null,
    platform_window: null,
    server_now: '2026-12-01T10:00:00Z',
    retry_after_seconds: null,
    poll_max_seconds: 60,
    page: {
      generation: 'frozen:1',
      origin_revision: null,
      country: 'FR',
      language: 'fr',
      published_at: '2026-12-01T10:00:00Z',
      fresh_until: '2026-12-01T13:00:00Z',
      freshness: 'fresh',
      items: works.map(work => ({ work, platforms: work.platforms })),
      offset: 0,
      limit: 20,
      total: 2,
      origin_unread: 0,
      failed_sources: [],
      catalogue_exhaustive: false,
      set_aside: 0,
      catalogue_cut: false,
      rules: { recent_months: 18, best_min_votes: 200, gems_min_rating: 7.2, gems_min_votes: 20 },
    },
    ...own,
  };
}
export function streamDetail(kind: WorkKind = 'tv', own: Partial<StreamDetail> = {}): StreamDetail {
  return {
    work: streamWork(kind),
    genres: ['Drama'],
    tagline: null,
    certification: null,
    cast: [],
    directors: [],
    producers: [],
    creators: [],
    trailer: null,
    runtime_minutes: null,
    episode_runtime_minutes: null,
    last_episode_runtime_minutes: null,
    seasons: 2,
    episodes: 12,
    availability_unavailable: false,
    server_now: '2026-12-01T10:00:00Z',
    ...own,
  };
}
