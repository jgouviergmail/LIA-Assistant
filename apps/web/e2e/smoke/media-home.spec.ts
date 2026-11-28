/**
 * The Media card of the home (lot I), against a mocked API.
 *
 * What a person must be able to rely on: tonight's picks and the cinema's best rated shown as the
 * section chose them, and the films of their list airing tonight; each broadcast a link opening
 * itself on the Media page, the film the cinema's best rated; the hours on the guide's clock,
 * named only when it is not theirs; a count the guide cannot give said as « at least »; nothing
 * overflows a phone, in light or in dark, and axe finds nothing.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { homeBriefing, homeRoutes, HOME_ORDER } from '../fixtures/dashboard-home';
import { awaitStyledPage, expectNoOverflow } from './overflow-report';
import { scanPage } from '../a11y/scan';
import type { CardSection, MediaData } from '../../src/types/briefing';
import type { TvBroadcast, TvChannel } from '../../src/types/media';

/** Six in the evening in Paris: tonight's prime time is still to come. */
const NOW = new Date('2026-11-27T17:00:00Z');

function channel(source_id: string, name: string, rank: number): TvChannel {
  return { source_id, name, logo_url: null, rank };
}

function broadcast(channel_id: string, title: string, start: string, stop: string): TvBroadcast {
  return {
    channel_id,
    start_at: start,
    stop_at: stop,
    title,
    subtitle: null,
    synopsis: null,
    synopsis_cut: false,
    categories: [],
    genre: 'movie',
    image_url: null,
    age_rating: null,
    rating: null,
    star_rating: null,
    season: null,
    episode: null,
    year: null,
    countries: [],
    is_new: false,
    is_rerun: false,
    has_subtitles: false,
    audio_described: false,
    film: null,
  };
}

const TF1 = channel('TF1.fr', 'TF1', 1);
const FRANCE2 = channel('France2.fr', 'France 2', 2);
const ARTE = channel('Arte.fr', 'Arte', 7);

function media(): CardSection<MediaData> {
  return {
    status: 'ok',
    data: {
      country: 'FR',
      zone: 'Europe/Paris',
      day: '2026-11-27',
      guide_state: 'ready',
      pool: 'main',
      broadcasts: [
        {
          broadcast: broadcast(
            'TF1.fr',
            'Le Grand Film',
            '2026-11-27T20:10:00Z',
            '2026-11-27T22:10:00Z'
          ),
          channel: TF1,
        },
        {
          broadcast: broadcast(
            'France2.fr',
            'Enquêtes du soir, une très longue série policière au titre interminable',
            '2026-11-27T20:05:00Z',
            '2026-11-27T21:45:00Z'
          ),
          channel: FRANCE2,
        },
        {
          broadcast: broadcast(
            'Arte.fr',
            'Les Sentiers de la musique',
            '2026-11-27T20:15:00Z',
            '2026-11-27T21:45:00Z'
          ),
          channel: ARTE,
        },
      ],
      cinema_state: 'used',
      film: {
        tmdb_id: 8,
        title: 'Nuit Blanche',
        original_title: 'Nuit Blanche',
        original_language: 'fr',
        release_date: '2026-11-25',
        overview: 'Une nuit dans une ville qui ne dort jamais.',
        genre_ids: [18],
        vote_average: 8.1,
        vote_count: 1830,
        poster_url: null,
        backdrop_url: null,
      },
      kept_state: 'used',
      kept: [
        {
          channel: ARTE,
          broadcast: broadcast(
            'Arte.fr',
            'La Traversée',
            '2026-11-27T21:50:00Z',
            '2026-11-27T23:40:00Z'
          ),
        },
      ],
      kept_found: 2,
      kept_exact: false,
    },
    generated_at: '2026-11-27T17:00:00Z',
    error_code: null,
    error_message: null,
    from_cache: false,
    stale_generated_at: null,
    last_attempt_at: null,
  };
}

for (const [width, theme, timezone] of [
  [1280, 'light', 'Europe/Paris'],
  [390, 'dark', 'America/New_York'],
] as const) {
  test(`the Media card shows tonight and opens the page where it is @ ${width}px ${theme}`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 950 });
    await page.clock.setFixedTime(NOW);
    const user = await authenticate({ language: 'en', timezone, theme });
    const payload = homeBriefing();
    payload.cards.media = media();
    await mockApi([
      ...homeRoutes(user, payload),
      idleNotificationStream,
      {
        url: '**/api/v1/config',
        json: {
          ...appConfig,
          features: { ...appConfig.features, media_enabled: true },
          capabilities: { media: { enabled: true, family: 'media' } },
        },
      },
      {
        url: '**/api/v1/briefing/preferences',
        json: { order: ['media', ...HOME_ORDER], hidden: [] },
      },
    ]);
    await page.goto('/en/dashboard');
    await awaitStyledPage(page, `media-home-${width}`);

    // The account's theme decides, never the system's: the page is dark when it says so.
    await expect(page.locator('html')).toHaveClass(
      theme === 'dark' ? /\bdark\b/ : /^(?!.*\bdark\b)/
    );
    const card = page.getByRole('region', { name: 'Tonight on screen', exact: true });
    await expect(card).toBeVisible();
    await card.scrollIntoViewIfNeeded();
    // The hour is the guide's (Paris), whatever the reader's clock: 21:10, never New York's.
    const pick = card.getByRole('link', { name: /^Le Grand Film on TF1 at 9:10\s?PM — / });
    await expect(pick).toHaveAttribute(
      'href',
      '/en/dashboard/media?view=prime&day=2026-11-27&channel=TF1.fr&at=2026-11-27T20%3A10%3A00Z'
    );
    await expect(
      card.getByRole('link', { name: /^Nuit Blanche, the best-rated film showing, rated 8\.1/ })
    ).toHaveAttribute('href', '/en/dashboard/media?tab=cinema&view=best_rated');
    await expect(card.getByRole('heading', { name: 'From your list' })).toBeVisible();
    await expect(card.getByRole('link', { name: /^La Traversée on Arte at / })).toHaveAttribute(
      'href',
      '/en/dashboard/media?view=day&day=2026-11-27&channel=Arte.fr&at=2026-11-27T21%3A50%3A00Z'
    );
    // The guide is still identifying its films: what it found beyond the list is « at least ».
    await expect(card.getByText('And at least 1 more tonight')).toBeVisible();
    // The guide runs on Paris time: named only for a reader on another clock.
    await expect(card.getByText(/^Time zone: /)).toHaveCount(timezone === 'Europe/Paris' ? 0 : 1);
    // The keyboard reaches a pick.
    await pick.focus();
    await expect(pick).toBeFocused();

    await card.screenshot({ path: testInfo.outputPath(`media-home-card-${width}-${theme}.png`) });
    await page.screenshot({ path: testInfo.outputPath(`media-home-${width}-${theme}.png`) });
    await expectNoOverflow(page, `media-home-${width}`);
    const { blocking, summary } = await scanPage(page, testInfo, `media-home-${width}`);
    expect(blocking, summary).toHaveLength(0);
  });
}
