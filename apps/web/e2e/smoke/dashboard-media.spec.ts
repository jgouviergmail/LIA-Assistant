/**
 * The « Média » destination (2026-11-26), against a mocked API.
 *
 * What a person must be able to rely on:
 *  - the header offers it right after the world, and the dock still holds its
 *    row at 1184 px, the narrowest width it is drawn at;
 *  - the guide opens on the person's own view, reads its times on the guide's
 *    clock, shows what airs now and how far it aired, and opens a broadcast whole
 *    (its credits, its film's trailer), the keyboard coming back where it was;
 *  - a star keeps a channel among the favourites at once, and is saved;
 *  - the whole grid opens on « now »;
 *  - the cinema shows its posters, opens a film whole and credits TMDB;
 *  - a poster's bookmark keeps a film at once, « My list » stays cinema-specific,
 *    its detail may say where it airs, and a film taken out leaves the list
 *    with the keyboard kept (lot G);
 *  - a broadcast is set as a reminder on the person's clock, said in place, and
 *    handed to the calendar's editor (lot G);
 *  - nothing overflows a phone, in light or in dark, and axe finds nothing;
 *  - on a phone (owner, 2026-11-27): the modes hold on one row, no row of controls scrolls
 *    sideways, the filters wait behind one button and their choices wrap, the first card
 *    begins in the first screen, and its picture is shown whole, as wide as the card;
 *  - the cinema is narrowed by genres and by one origin, asked of the API and shown among
 *    what is applied; a film names who directed and who produced it, and where it comes from;
 *  - with the section's AI (lot H): tonight's picks with their reasons and their cost, a pick
 *    opening its dialog in its tab, « why watch it » and a translation in a dialog, a search in
 *    plain words set as the filters, shown and editable — and none of it without the AI.
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';

import { test, expect, type MockRoute } from '../fixtures';
import { FONT_SIZE_MAX_PX } from '../../src/constants/fonts';
import { keepShot } from '../fixtures/evidence';
import { PALETTE } from '../fixtures/gradient-png';
import { mediaProofImage } from '../fixtures/media-proof-image';
import { platformRoutes } from '../fixtures/media-platforms';

/** 21:30 in Paris: the first part of the evening is on air. */
const NOW = new Date('2026-11-26T20:30:00Z');
const UTC = (hour: number, minute = 0, day = 26) =>
  new Date(Date.UTC(2026, 10, day, hour, minute)).toISOString();

function config(media: boolean, ai = false) {
  return {
    sse: { heartbeat_interval_seconds: 30 },
    rate_limits: { enabled: false, per_minute: 60, burst: 10 },
    i18n: { supported_languages: ['en', 'fr', 'de', 'es', 'it', 'zh'], default_language: 'en' },
    features: { media_enabled: media, media_ai_enabled: ai, world_enabled: true },
    capabilities: {
      media: { enabled: media, family: 'media' },
      media_ai: { enabled: ai, family: 'media' },
      world: { enabled: true, family: 'world' },
    },
    api_version: 'v1',
  };
}

// --- Hermetic images, optionally local photographic fixtures for visual review ---------

function picture(index: number): string {
  return `/api/v1/media/images/demo-${index}`;
}

// --- The guide -------------------------------------------------------------------------------

const CHANNELS = [
  ['TF1.fr', 'TF1'],
  ['France2.fr', 'France 2'],
  ['France3.fr', 'France 3'],
  ['CanalPlus.fr', 'Canal+'],
  ['Arte.fr', 'Arte'],
  ['M6.fr', 'M6'],
] as const;

const EVENING: Record<
  string,
  { title: string; genre: string; synopsis: string; from: number; to: number }
> = {
  'TF1.fr': {
    title: 'Le Grand Film',
    genre: 'movie',
    synopsis:
      'Un homme revient dans la ville de son enfance pour comprendre ce qui a éloigné les siens.',
    from: 10,
    to: 115,
  },
  'France2.fr': {
    title: 'Enquêtes du soir',
    genre: 'series',
    synopsis: 'Une commissaire reprend une affaire classée vingt ans plus tôt.',
    from: 5,
    to: 95,
  },
  'France3.fr': {
    title: 'Des racines et des ailes',
    genre: 'documentary',
    synopsis: 'Voyage au cœur des villages perchés du Sud.',
    from: 5,
    to: 120,
  },
  'CanalPlus.fr': {
    title: 'Match du soir',
    genre: 'sport',
    synopsis: 'Le choc de la soirée, en direct.',
    from: 0,
    to: 110,
  },
  'Arte.fr': {
    title: 'Les Sentiers de la musique',
    genre: 'music',
    synopsis: 'Un orchestre traverse l’Europe en train.',
    from: 15,
    to: 105,
  },
  'M6.fr': {
    title: 'La Grande Cuisine',
    genre: 'entertainment',
    synopsis: 'Huit candidats, une cuisine, une finale.',
    from: 10,
    to: 130,
  },
};

function broadcastOf(sourceId: string, index: number) {
  const plan = EVENING[sourceId];
  return {
    channel_id: sourceId,
    start_at: UTC(20, plan.from),
    stop_at: new Date(Date.parse(UTC(20, 0)) + plan.to * 60_000).toISOString(),
    title: plan.title,
    subtitle: null,
    synopsis: plan.synopsis,
    synopsis_cut: false,
    categories: [],
    genre: plan.genre,
    image_url: picture(index),
    age_rating: null,
    rating: null,
    star_rating: null,
    season: null,
    episode: null,
    year: 2024,
    countries: [],
    is_new: index === 1,
    is_rerun: false,
    has_subtitles: true,
    audio_described: false,
    film:
      sourceId === 'TF1.fr'
        ? {
            tmdb_id: 7,
            title: 'Le Grand Film',
            year: 2024,
            vote_average: 7.4,
            vote_count: 1234,
            poster_url: picture(5),
          }
        : null,
  };
}

function schedules() {
  return CHANNELS.map(([sourceId, name], index) => ({
    channel: { source_id: sourceId, name, logo_url: null, rank: index + 1 },
    broadcasts: [broadcastOf(sourceId, index)],
    following: null,
  }));
}

function guideFor(view: string) {
  const grid = view === 'grid' || view === 'day';
  return {
    country: 'FR',
    zone: 'Europe/Paris',
    view,
    state: 'ready',
    day: '2026-11-26',
    days: ['2026-11-26', '2026-11-27', '2026-11-28', '2026-11-29', '2026-11-30'],
    window_start: grid ? UTC(5) : UTC(17),
    window_end: grid ? UTC(5, 0, 27) : UTC(0, 0, 27),
    now: NOW.toISOString(),
    channels: schedules(),
    total_channels: CHANNELS.length,
    offset: 0,
    limit: 20,
    genres_available: true,
    source: { name: 'epg.pw', url: 'https://epg.pw/' },
  };
}

const DETAIL = {
  broadcast: broadcastOf('TF1.fr', 0),
  channel: { source_id: 'TF1.fr', name: 'TF1', logo_url: null, rank: 1 },
  description:
    'Un homme revient dans la ville de son enfance pour comprendre ce qui a éloigné les siens. Une chronique sensible portée par une distribution remarquable.',
  credits: { director: ['Jane Doe'], actor: ['John Roe', 'Ann Poe'] },
  language: 'fr',
};

// --- The cinema ------------------------------------------------------------------------------

const FILMS = [
  'Le Grand Film',
  'Nuit Blanche',
  'La Traversée',
  'Les Îles',
  'Hiver',
  'Le Dernier Train',
  'Des Ombres',
  'Lumière Bleue',
].map((title, index) => ({
  tmdb_id: 7 + index,
  title,
  original_title: index === 0 ? 'The Great Film' : title,
  original_language: index === 0 ? 'en' : 'fr',
  release_date: '2026-11-25',
  overview: 'Une histoire.',
  genre_ids: [18],
  vote_average: index === 3 ? null : 6.2 + index * 0.3,
  vote_count: index === 3 ? 0 : 120 * (index + 1),
  poster_url: `${picture(index % PALETTE.length)}?poster=1`,
  backdrop_url: picture((index + 2) % PALETTE.length),
}));

function cinemaFor(view: string, origin: string | null = null) {
  return {
    country: 'FR',
    view,
    origin,
    origin_unread: 0,
    state: 'ready',
    unavailable_reason: null,
    today: '2026-11-26',
    week_start: '2026-11-25',
    week_end: '2026-12-01',
    items: FILMS,
    total: FILMS.length,
    offset: 0,
    limit: 40,
    complete: true,
  };
}

const FILM_DETAIL = {
  film: { ...FILMS[0], overview: 'Un homme revient dans la ville de son enfance pour comprendre.' },
  overview_language: null,
  runtime_minutes: 125,
  genres: ['Drame'],
  tagline: 'Rentrer, enfin.',
  regional_release: '2026-11-25',
  regional_release_kind: 'theatrical',
  certification: 'Tous publics',
  directors: [{ name: 'Jane Doe', role: null, photo_url: null }],
  producers: [{ name: 'Sam Lee', role: null, photo_url: null }],
  origin_countries: ['FR', 'BE'],
  cast: [
    { name: 'John Roe', role: 'Paul', photo_url: null },
    { name: 'Ann Poe', role: 'Claire', photo_url: null },
  ],
  trailer: {
    url: 'https://www.youtube.com/watch?v=abc',
    name: 'Bande-annonce',
    kind: 'Trailer',
    language: 'fr',
    official: true,
  },
};

// --- The list (lot G) --------------------------------------------------------------------------

/** What the person keeps and what the page sent: the server's side of the list. */
interface MediaState {
  kept: number[];
  puts: number[];
  deletes: number[];
  reminders: Record<string, unknown>[];
  /** The origin each read of the cinema asked for (`null`: none). */
  origins: (string | null)[];
}

function freshState(kept: number[] = []): MediaState {
  return { kept: [...kept], puts: [], deletes: [], reminders: [], origins: [] };
}

/** « Nuit Blanche » (8) airs on Arte on Saturday at 20:55 in Paris, and twice more. */
function airingOf(day: number, hour: number, minute: number) {
  return {
    channel: { source_id: 'Arte.fr', name: 'Arte', logo_url: null, rank: 5 },
    broadcast: {
      ...broadcastOf('Arte.fr', 4),
      title: 'Nuit Blanche',
      genre: 'movie',
      start_at: UTC(hour, minute, day),
      stop_at: UTC(hour + 2, minute, day),
      film: null,
    },
  };
}

const AIRINGS = [airingOf(28, 19, 55), airingOf(30, 20, 40)];
/** Where the doubled guide's days end (midnight in Paris on Friday 4 December). */
const COVERED_UNTIL = '2026-12-03T23:00:00.000Z';

function keptItem(tmdbId: number) {
  const film = FILMS.find(item => item.tmdb_id === tmdbId) ?? FILMS[0];
  const airs = tmdbId === 8;
  return {
    tmdb_id: film.tmdb_id,
    title: film.title,
    original_title: film.original_title === film.title ? null : film.original_title,
    release_date: film.release_date,
    poster_url: film.poster_url,
    added_at: UTC(18),
    next_airing: airs ? AIRINGS[0] : null,
    airings_total: airs ? 3 : 0,
  };
}

function detailOf(tmdbId: number) {
  const film = FILMS.find(item => item.tmdb_id === tmdbId) ?? FILMS[0];
  return { ...FILM_DETAIL, film: { ...film, overview: FILM_DETAIL.film.overview } };
}

const json = (body: unknown) => ({ contentType: 'application/json', body: JSON.stringify(body) });

function listRoutes(state: MediaState): MockRoute[] {
  return [
    {
      url: /\/api\/v1\/media\/watchlist\/works\/ids(\?.*)?$/,
      handler: route =>
        route.fulfill(
          json({
            refs: state.kept.map(tmdb_id => ({ kind: 'movie', tmdb_id })),
            total: state.kept.length,
            maximum: 200,
          })
        ),
    },
    {
      url: /\/api\/v1\/media\/watchlist(\?.*)?$/,
      handler: route =>
        route.fulfill(
          json({
            items: state.kept.map(keptItem),
            total: state.kept.length,
            offset: 0,
            limit: 24,
            country: 'FR',
            zone: 'Europe/Paris',
            covered_until: COVERED_UNTIL,
            watchlist_max: 200,
          })
        ),
    },
    {
      url: /\/api\/v1\/media\/watchlist\/\d+$/,
      handler: async route => {
        const tmdbId = Number(route.request().url().split('/').pop());
        if (route.request().method() === 'PUT') {
          state.puts.push(tmdbId);
          state.kept = [tmdbId, ...state.kept.filter(id => id !== tmdbId)];
          await route.fulfill(
            json({ ...keptItem(tmdbId), ref: { kind: 'movie', tmdb_id: tmdbId } })
          );
          return;
        }
        state.deletes.push(tmdbId);
        state.kept = state.kept.filter(id => id !== tmdbId);
        await route.fulfill({ status: 204, body: '' });
      },
    },
    {
      url: /\/api\/v1\/media\/cinema\/films\/\d+\/airings$/,
      handler: route => {
        const tmdbId = Number(route.request().url().split('/').at(-2));
        const airs = tmdbId === 8;
        return route.fulfill(
          json({
            tmdb_id: tmdbId,
            country: 'FR',
            zone: 'Europe/Paris',
            airings: airs ? AIRINGS : [],
            total: airs ? 3 : 0,
            covered_until: COVERED_UNTIL,
          })
        );
      },
    },
    {
      url: /\/api\/v1\/media\/cinema\/films\/\d+$/,
      handler: route =>
        route.fulfill(json(detailOf(Number(route.request().url().split('/').pop())))),
    },
    {
      url: /\/api\/v1\/reminders$/,
      handler: async route => {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        state.reminders.push(body);
        await route.fulfill(
          json({
            id: 'reminder-1',
            content: body.content,
            trigger_at: '2026-11-26T20:05:00Z',
            user_timezone: 'Europe/Paris',
          })
        );
      },
    },
  ];
}

// --- The routes ------------------------------------------------------------------------------

function mediaRoutes(saved: unknown[], state: MediaState = freshState()): MockRoute[] {
  return [
    { url: '**/api/v1/config', json: config(true) },
    { url: '**/api/v1/media/stream/genres', json: { movie: [], tv: [] } },
    ...platformRoutes(),
    {
      url: /\/api\/v1\/media\/preferences(\?.*)?$/,
      handler: async route => {
        const request = route.request();
        const body = request.method() === 'PATCH' ? request.postDataJSON() : {};
        if (request.method() === 'PATCH') saved.push(body);
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify({
            country: 'FR',
            country_chosen: null,
            tv_view: 'prime',
            cinema_view: 'all',
            favorite_channels: (body as { favorite_channels?: string[] }).favorite_channels ?? [],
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
            favorite_tv_genres: ['documentary'],
            favorite_cinema_genres: [18],
            favorite_cinema_genres_max: 30,
            stream_view: 'all',
            stream_kind: null,
            favorite_stream_platforms: [],
            favorite_stream_movie_genres: [],
            favorite_stream_tv_genres: [],
            favorite_stream_genres_max: 30,
            favorite_stream_platforms_max: 8,
          }),
        });
      },
    },
    {
      url: /\/api\/v1\/media\/tv\/guide(\?.*)?$/,
      handler: async route => {
        const view = new URL(route.request().url()).searchParams.get('view') ?? 'prime';
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify(guideFor(view)),
        });
      },
    },
    { url: /\/api\/v1\/media\/tv\/broadcast(\?.*)?$/, json: DETAIL },
    {
      url: /\/api\/v1\/media\/cinema(\?.*)?$/,
      handler: async route => {
        const asked = new URL(route.request().url()).searchParams;
        const origin = asked.get('origin');
        state.origins.push(origin);
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify(cinemaFor(asked.get('view') ?? 'all', origin)),
        });
      },
    },
    {
      url: /\/api\/v1\/media\/cinema\/genres$/,
      json: [
        { id: 28, name: 'Action' },
        { id: 35, name: 'Comédie' },
        { id: 18, name: 'Drame' },
        { id: 878, name: 'Science-Fiction' },
      ],
    },
    { url: /\/api\/v1\/media\/cinema\/films\/\d+$/, json: FILM_DETAIL },
    {
      // Poster fixtures keep their source aspect ratio; TV stills use a wide frame.
      url: /\/api\/v1\/media\/images\/demo-\d+(\?.*)?$/,
      handler: async route => {
        const reference = new URL(route.request().url()).pathname.split('demo-').pop();
        const index = Number(reference) % PALETTE.length;
        await route.fulfill({
          ...mediaProofImage(index, new URL(route.request().url()).searchParams.has('poster')),
          headers: {
            'Access-Control-Allow-Origin': new URL(route.request().url()).origin,
            'Access-Control-Allow-Credentials': 'true',
            'Cross-Origin-Resource-Policy': 'cross-origin',
          },
        });
      },
    },
    // Registered last, so that they answer before the listing's own film detail.
    ...listRoutes(state),
  ];
}

async function openMedia(page: Page, width: number, height: number, at: Date = NOW) {
  await page.clock.setFixedTime(at);
  await page.setViewportSize({ width, height });
  await page.goto('/en/dashboard/media');
  await expect(page.getByRole('heading', { level: 1, name: 'Media' })).toBeVisible();
}

async function expectNoAxeViolation(page: Page) {
  const scan = await new AxeBuilder({ page }).include('main').analyze();
  expect(scan.violations).toEqual([]);
}

async function expectNoPageOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
}

/**
 * No row of controls scrolls sideways (owner, 2026-11-27: « les filtres sont en scrolling
 * horizontal avec une barre de défilement en dessous »). Whatever holds a button, a list or
 * a field of the shown tab and scrolls on the X axis is found, the programme grid apart: a
 * timeline is content, and it says so (`region`).
 */
async function sidewaysControls(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const panel = document.querySelector('[role="tabpanel"]:not([hidden])') ?? document.body;
    return [...panel.querySelectorAll<HTMLElement>('*')]
      .filter(element => {
        if (element.closest('[role="region"]')) return false;
        const overflow = getComputedStyle(element).overflowX;
        const scrolls = overflow === 'auto' || overflow === 'scroll';
        return (
          scrolls &&
          element.scrollWidth > element.clientWidth + 1 &&
          element.querySelector('button, select, input, a') !== null
        );
      })
      .map(element => element.className.toString().slice(0, 80));
  });
}

async function expectNoSidewaysControls(page: Page) {
  expect(await sidewaysControls(page)).toEqual([]);
}

/**
 * What is wrong with the mode switchers shown (`Segmented`): a label on two lines, a label
 * running out of its cell, a cell out of its switcher — whatever the font, the text size or
 * the language — and, where `oneRow` is asked, cells on more than one row. Measured on the
 * label's own text (its line boxes), never the button: a word wider than its cell overflows
 * a box unmoved.
 */
async function switcherFaults(page: Page, oneRow: boolean): Promise<string[]> {
  return page.evaluate(holdOneRow => {
    const faults: string[] = [];
    const groups = document.querySelectorAll<HTMLElement>('[role="group"][data-cells]');
    for (const group of groups) {
      if (group.offsetParent === null) continue;
      const box = group.getBoundingClientRect();
      const buttons = [...group.querySelectorAll<HTMLElement>('button')];
      const rows = new Set(buttons.map(button => Math.round(button.getBoundingClientRect().top)));
      if (holdOneRow && rows.size > 1) {
        faults.push(`« ${group.getAttribute('aria-label')} » on ${rows.size} rows`);
      }
      for (const button of buttons) {
        const cell = button.getBoundingClientRect();
        const label = (button.textContent ?? '').trim();
        const lines: DOMRect[] = [];
        const walker = document.createTreeWalker(button, NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
          if (!node.textContent?.trim()) continue;
          const range = document.createRange();
          range.selectNodeContents(node);
          lines.push(...[...range.getClientRects()].filter(rect => rect.width > 0));
        }
        const tops = new Set(lines.map(rect => Math.round(rect.top))).size;
        if (tops > 1) faults.push(`« ${label} » on ${tops} lines`);
        if (lines.some(rect => rect.left < cell.left - 0.5 || rect.right > cell.right + 0.5)) {
          faults.push(`« ${label} » out of its cell`);
        }
        if (cell.left < box.left - 0.5 || cell.right > box.right + 0.5) {
          faults.push(`« ${label} » out of its switcher`);
        }
      }
    }
    return faults;
  }, oneRow);
}

/** The switchers' faults on the guide's and the cinema's first screens, in the six languages. */
async function switcherFaultsInSixLanguages(
  page: Page,
  width: number,
  oneRow: boolean
): Promise<string[]> {
  const faults: string[] = [];
  await page.setViewportSize({ width, height: 700 });
  for (const lng of ['en', 'fr', 'de', 'es', 'it', 'zh']) {
    await page.goto(`/${lng}/dashboard/media`);
    await expect(page.getByRole('tab').first()).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('heading', { name: 'TF1' })).toBeVisible();
    // Measured in the font the page draws, never in its fallback while it loads.
    await page.evaluate(() => document.fonts.ready);
    const tv = await switcherFaults(page, oneRow);
    faults.push(...tv.map(fault => `${width} ${lng} TV: ${fault}`));
    await page.getByRole('tab').nth(1).click();
    await expect(page.getByRole('tab').nth(1)).toHaveAttribute('aria-selected', 'true');
    await expect(
      page.getByRole('tabpanel').getByRole('button', { name: 'Nuit Blanche', exact: true })
    ).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    const cinema = await switcherFaults(page, oneRow);
    faults.push(...cinema.map(fault => `${width} ${lng} cinema: ${fault}`));
    await expectNoPageOverflow(page);
  }
  return faults;
}

/**
 * Whether the cinema's selection list cuts the label it shows: the list is measured against
 * the same list, drawn by the browser with that one label alone (its arrow, its padding, its
 * font), never against a guessed width. `null` when it shows the label whole.
 */
async function selectionCut(page: Page): Promise<string | null> {
  const list = page.getByRole('tabpanel').locator('select:not([aria-hidden="true"])').first();
  return list.evaluate(element => {
    const select = element as HTMLSelectElement;
    const chosen = select.selectedOptions[0]?.text ?? '';
    const probe = select.cloneNode(false) as HTMLSelectElement;
    probe.removeAttribute('id');
    probe.style.cssText =
      'position:absolute;visibility:hidden;width:auto;min-width:0;max-width:none';
    const option = document.createElement('option');
    option.text = chosen;
    probe.append(option);
    select.parentElement?.append(probe);
    const needs = probe.getBoundingClientRect().width;
    probe.remove();
    const has = select.getBoundingClientRect().width;
    return has + 0.5 < needs
      ? `« ${chosen} » needs ${Math.round(needs)} px, has ${Math.round(has)}`
      : null;
  });
}

test.describe('the Media destination', () => {
  test('leads from the header to the guide, which opens a broadcast whole', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const saved: unknown[] = [];
    await authenticate();
    await mockApi(mediaRoutes(saved));
    await openMedia(page, 1280, 900);

    // Media stands under « Stay informed », with the weather (owner, 2026-12-02): the row
    // shows the rubric — said to hold the page on screen — and the rubric opens Media.
    const rubric = page
      .locator('header nav')
      .getByRole('button', { name: 'Stay informed', exact: true });
    await expect(rubric).toHaveAttribute('aria-current', 'true');
    await rubric.click();
    await expect(page.getByRole('menuitem', { name: 'Media', exact: true })).toHaveAttribute(
      'href',
      /\/dashboard\/media$/
    );
    await page.keyboard.press('Escape');
    await expect(page.getByRole('menu')).toHaveCount(0);

    await expect(page.getByRole('tab', { name: 'TV', exact: true })).toHaveAttribute(
      'aria-selected',
      'true'
    );
    // Four modes on one row; an evening holds its two parts, the first one shown.
    const modes = page.getByRole('group', { name: 'Views' });
    await expect(modes.getByRole('button')).toHaveText(['Live', 'Evening', 'Day', 'Grid']);
    await expect(modes.getByRole('button', { name: 'Evening' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    await expect(page.getByRole('button', { name: 'Prime time' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    await expect(page.getByRole('heading', { name: 'TF1' })).toBeVisible();
    // Read on the guide's clock: 20:10 UTC is 21:10 in Paris, « 9:10 PM » in English.
    await expect(page.getByText(/^9:10\sPM$/).first()).toBeVisible();
    await expect(page.getByRole('progressbar').first()).toBeVisible();

    await expectNoAxeViolation(page);
    await page.screenshot({
      path: test.info().outputPath('media-tv-1280-light.png'),
      fullPage: true,
    });

    const title = page.getByRole('button', { name: 'Le Grand Film', exact: true });
    await title.click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('heading', { name: 'Le Grand Film' })).toBeVisible();
    await expect(dialog.getByText('Jane Doe')).toBeVisible();
    await expect(dialog.getByRole('link', { name: /Watch the trailer/ })).toHaveAttribute(
      'href',
      'https://www.youtube.com/watch?v=abc'
    );
    await page.screenshot({ path: test.info().outputPath('media-broadcast-1280-light.png') });
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(title).toBeFocused();

    // A star changes at once and is saved with the whole list.
    await page.getByRole('button', { name: 'Add TF1 to your favourite channels' }).click();
    await expect(
      page.getByRole('button', { name: 'Remove TF1 from your favourite channels' })
    ).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(() => saved).toEqual([{ favorite_channels: ['TF1.fr'] }]);

    // The whole grid opens on « now ».
    await modes.getByRole('button', { name: 'Grid' }).click();
    const grid = page.getByRole('region', { name: 'Programme grid' });
    await expect(grid).toBeVisible();
    expect(await grid.evaluate(element => element.scrollLeft)).toBeGreaterThan(0);
    await expect(page).toHaveURL(/\?view=grid$/);
    await page.screenshot({ path: test.info().outputPath('media-grid-1280-light.png') });
  });

  test('opens a broadcast a link names, a channel far down the guide included', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // What the home card and the airing alert link to: a channel the guide's first page of
    // channels does not hold, named with the broadcast's start.
    const far = {
      ...DETAIL,
      broadcast: { ...broadcastOf('TF1.fr', 0), channel_id: 'Gulli.fr', title: 'Le Polar du soir' },
      channel: { source_id: 'Gulli.fr', name: 'Gulli', logo_url: null, rank: null },
    };
    const asked: string[] = [];
    await authenticate({ font_size: FONT_SIZE_MAX_PX });
    await mockApi([
      ...mediaRoutes([]),
      {
        url: /\/api\/v1\/media\/tv\/broadcast(\?.*)?$/,
        handler: async route => {
          asked.push(new URL(route.request().url()).search);
          await route.fulfill({ contentType: 'application/json', body: JSON.stringify(far) });
        },
      },
    ]);
    await page.clock.setFixedTime(NOW);
    await page.setViewportSize({ width: 1280, height: 900 });
    const at = encodeURIComponent(far.broadcast.start_at);
    await page.goto(`/en/dashboard/media?view=prime&day=2026-11-26&channel=Gulli.fr&at=${at}`);

    const dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('heading', { name: 'Le Polar du soir' })).toBeVisible();
    await expect(dialog).toHaveAccessibleDescription(
      /^Gulli Thursday, November 26 9:10 PM – 10:55 PM /
    );
    expect(new URLSearchParams(asked[0]).get('channel')).toBe('Gulli.fr');
    // Opened once: the address names the view alone, so a reload does not open it again.
    await expect(page).toHaveURL(/\/en\/dashboard\/media\?view=prime&day=2026-11-26$/);
    await page.screenshot({ path: testInfo.outputPath('media-named-broadcast-1280.png') });
    await expectNoAxeViolation(page);

    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await page.reload();
    await expect(page.getByRole('heading', { level: 1, name: 'Media' })).toBeVisible();
    await expect(page.getByRole('dialog')).toHaveCount(0);

    // On the narrowest phone, with a long regional channel name and the largest text: the
    // line breaks between its facts or inside the name, never inside the hours or the
    // duration, and nothing leaves the dialog sideways. A fact is a box of its own, so its
    // lines are counted on its TEXT (a range), never on the box.
    far.channel.name = 'SWR Fernsehen Rheinland-Pfalz HD';
    await page.setViewportSize({ width: 320, height: 800 });
    await page.goto(`/en/dashboard/media?view=prime&day=2026-11-26&channel=Gulli.fr&at=${at}`);
    const narrow = page.getByRole('dialog');
    await expect(narrow.getByRole('heading', { name: 'Le Polar du soir' })).toBeVisible();
    // Centred on a phone too (owner, 2026-12-05), no longer a sheet rising from the bottom.
    await expect
      .poll(async () => {
        const frame = await narrow.boundingBox();
        return frame ? Math.abs(frame.y + frame.height / 2 - 400) : Infinity;
      })
      .toBeLessThanOrEqual(2);
    const line = await narrow.evaluate(element => {
      const lines = (fact: Element) => {
        const range = document.createRange();
        range.selectNodeContents(fact);
        return new Set([...range.getClientRects()].map(rect => Math.round(rect.top))).size;
      };
      const facts = [...element.querySelectorAll('p span')];
      return {
        name: lines(facts.find(fact => fact.textContent?.startsWith('SWR'))!),
        whole: [...element.querySelectorAll('[data-part]')].map(fact => [
          fact.getAttribute('data-part'),
          lines(fact),
        ]),
        overflow: element.scrollWidth - element.clientWidth,
      };
    });
    // The case is the narrow one: the name does break.
    expect(line.name).toBeGreaterThan(1);
    expect(line.whole).toEqual([
      ['hours', 1],
      ['duration', 1],
    ]);
    expect(line.overflow).toBeLessThanOrEqual(0);
    await page.screenshot({ path: testInfo.outputPath('media-named-broadcast-320.png') });
  });

  test('shows the cinema and opens a film whole, its credits left to the settings', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const state = freshState();
    await authenticate();
    await mockApi(mediaRoutes([], state));
    await openMedia(page, 1280, 900);

    await page.getByRole('tab', { name: 'Cinema' }).click();
    await expect(page).toHaveURL(/\?tab=cinema$/);
    await expect(page.getByRole('button', { name: 'Nuit Blanche', exact: true })).toBeVisible();
    // The data's credits stand in Settings › Media (owner, 2026-12-01): the lists carry
    // neither TMDB's notice nor its logo (`settings-media.spec.ts` holds them there).
    await expect(page.getByText(/This product uses TMDB/)).toHaveCount(0);
    await expect(page.getByAltText('TMDB, The Movie Database')).toHaveCount(0);
    await expectNoAxeViolation(page);
    await page.screenshot({
      path: test.info().outputPath('media-cinema-1280-light.png'),
      fullPage: true,
    });

    await page.getByRole('button', { name: 'Le Grand Film', exact: true }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByText('Original title: The Great Film')).toBeVisible();
    await expect(dialog.getByText('Ann Poe')).toBeVisible();
    // Who directed it and who produced it, each under its own heading; where it comes
    // from, the countries named in the reader's language.
    await expect(dialog.getByRole('heading', { name: 'Directed by' })).toBeVisible();
    await expect(dialog.getByText('Jane Doe')).toBeVisible();
    await expect(dialog.getByRole('heading', { name: 'Produced by' })).toBeVisible();
    await expect(dialog.getByText('Sam Lee')).toBeVisible();
    await expect(dialog.getByText('France and Belgium')).toBeVisible();
    await expect(dialog.getByRole('link', { name: /See the film on TMDB/ })).toHaveAttribute(
      'href',
      'https://www.themoviedb.org/movie/7'
    );
    await page.screenshot({ path: test.info().outputPath('media-film-1280-light.png') });
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();

    // « My genres » stands on the page, the filters' panel closed (owner, 2026-12-02): one
    // press applies the person's genres, a second takes them away.
    await expect(page.getByRole('region', { name: 'Filters' })).toHaveCount(0);
    const mine = page.getByRole('button', { name: 'My genres' });
    // A square on the search's line, between the search and « Filters » (owner, 2026-12-05).
    const [field, heart, filtersBox] = await Promise.all([
      page.getByRole('searchbox', { name: 'Search for a film' }).boundingBox(),
      mine.boundingBox(),
      page.locator('[data-focus-key="filters:button"]:visible').boundingBox(),
    ]);
    expect(heart!.x).toBeGreaterThanOrEqual(field!.x + field!.width - 1);
    expect(heart!.x + heart!.width).toBeLessThanOrEqual(filtersBox!.x + 1);
    expect(
      Math.abs(heart!.y + heart!.height / 2 - (filtersBox!.y + filtersBox!.height / 2))
    ).toBeLessThanOrEqual(1);
    await mine.click();
    await expect(mine).toHaveAttribute('aria-pressed', 'true');
    await expect(
      page
        .getByRole('group', { name: 'Filters applied' })
        .getByRole('button', { name: 'Remove the filter Drame' })
    ).toBeVisible();
    await keepShot(page, 'media-cinema-my-genres-1280-light.png');
    await mine.click();
    await expect(page.getByRole('group', { name: 'Filters applied' })).toHaveCount(0);

    // The films are narrowed by where they come from: one choice in a native list, the
    // countries named by the engine in the reader's language, then the parts of the world.
    await page.getByRole('button', { name: 'Filters' }).click();
    // The panel keeps the genres one by one, without the chip that left it.
    await expect(
      page.getByRole('region', { name: 'Filters' }).getByRole('button', { name: 'My genres' })
    ).toHaveCount(0);
    const origin = page.getByLabel('Origin', { exact: true });
    await expect(origin.locator('optgroup')).toHaveCount(2);
    await expect(origin.getByRole('option', { name: 'South Korea' })).toBeAttached();
    await expect(origin.getByRole('option', { name: 'United Kingdom' })).toBeAttached();
    await expect(origin.getByRole('option', { name: 'Latin America' })).toBeAttached();
    await origin.focus();
    await origin.selectOption({ label: 'South Korea' });
    await expect.poll(() => state.origins.at(-1)).toBe('kr');
    // Shown among what is applied, counted on the button, and taken away by a press.
    await expect(page.getByRole('button', { name: /^Filters/ })).toContainText('1');
    const applied = page.getByRole('group', { name: 'Filters applied' });
    await applied.getByRole('button', { name: 'Remove the filter South Korea' }).click();
    await expect.poll(() => state.origins.at(-1)).toBeNull();
    await expect(origin).toHaveValue('');

    // « My genres » applies the genres the person prefers in one press.
    await page.getByRole('button', { name: 'My genres' }).click();
    await expect(applied.getByRole('button', { name: 'Remove the filter Drame' })).toBeVisible();
    await expectNoAxeViolation(page);
    await page.screenshot({ path: test.info().outputPath('media-cinema-filters-1280-light.png') });
  });

  /**
   * The search and the section's acts hold ONE line on a phone (owner, 2026-12-05: pressing « My
   * genres » counted a filter on « Filters », and the line broke in two): the acts keep their
   * size, the search gives way.
   */
  for (const width of [390, 320]) {
    test(`keeps the search and its acts on one line once « My genres » is pressed at ${width}px`, async ({
      page,
      authenticate,
      mockApi,
    }) => {
      await authenticate();
      await mockApi(mediaRoutes([]));
      await openMedia(page, width, 844);

      for (const tab of ['TV', 'Cinema'] as const) {
        if (tab === 'Cinema') await page.getByRole('tab', { name: 'Cinema' }).click();
        const genres = page.getByRole('button', { name: 'My genres' });
        await genres.click();
        await expect(genres).toHaveAttribute('aria-pressed', 'true');
        await expect(page.getByRole('button', { name: /^Filters/ })).toContainText('1');
        // The bar: the search's place, then the acts' — centred on ONE line.
        const bar = genres.locator('xpath=../..');
        const parts = await bar.evaluate(element =>
          [...element.children].map(child => {
            const box = child.getBoundingClientRect();
            return { middle: box.top + box.height / 2, width: box.width };
          })
        );
        expect(parts.length).toBe(2);
        expect(Math.abs(parts[0].middle - parts[1].middle)).toBeLessThanOrEqual(1);
        // The search gave way, and is still there to type in.
        expect(parts[0].width).toBeGreaterThan(40);
        await expectNoPageOverflow(page);
        await keepShot(page, `media-${tab.toLowerCase()}-genres-line-${width}.png`);
      }
    });
  }

  test('reads on a phone, in dark, without overflowing', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ theme: 'dark' });
    await mockApi(mediaRoutes([]));
    await openMedia(page, 390, 844);

    await expect(page.getByRole('heading', { name: 'TF1' })).toBeVisible();
    await expectNoPageOverflow(page);
    await expectNoSidewaysControls(page);
    // The four modes hold on ONE row, each whole in the screen.
    const modes = page.getByRole('group', { name: 'Views' }).getByRole('button');
    const tops = await modes.evaluateAll(buttons =>
      buttons.map(button => Math.round(button.getBoundingClientRect().top))
    );
    expect(new Set(tops).size).toBe(1);
    for (const mode of await modes.all()) await expect(mode).toBeInViewport({ ratio: 1 });
    // The person came for the programmes: the first card begins in the first screen, and
    // its picture is shown WHOLE (16:9), as wide as the card — nothing left empty beside it.
    const first = page.locator('section[aria-labelledby]').first();
    const card = (await first.boundingBox())!;
    expect(card.y).toBeLessThan(844 / 2);
    // « My genres » (or where to choose them) is on the page itself, whole in the first
    // screen, before any panel is opened (owner, 2026-12-02).
    await expect(
      page
        .getByRole('button', { name: 'My genres' })
        .or(page.getByRole('link', { name: 'Choose my genres' }))
    ).toBeInViewport({ ratio: 1 });
    await keepShot(page, 'media-tv-my-genres-390-dark.png');
    const picture = (await first.locator('picture img').boundingBox())!;
    expect(Math.abs(picture.width - card.width)).toBeLessThanOrEqual(2);
    expect(Math.abs(picture.width / picture.height - 16 / 9)).toBeLessThan(0.02);
    // On a phone the page's frame is asked (as wide as the card), never the small one.
    await expect(first.locator('picture img')).toHaveJSProperty('complete', true);
    expect(
      await first
        .locator('picture img')
        .evaluate(image =>
          new URL((image as HTMLImageElement).currentSrc).searchParams.get('variant')
        )
    ).toBe('hero');
    await expectNoAxeViolation(page);
    await page.screenshot({
      path: test.info().outputPath('media-tv-390-dark.png'),
      fullPage: true,
    });

    // The filters wait behind one button; open, their choices wrap and nothing scrolls.
    await expect(page.getByRole('group', { name: 'Genres' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Filters' }).click();
    const genres = page.getByRole('group', { name: 'Genres' });
    await expect(genres).toBeVisible();
    const rows = await genres
      .getByRole('button')
      .evaluateAll(
        chips => new Set(chips.map(chip => Math.round(chip.getBoundingClientRect().top))).size
      );
    expect(rows).toBeGreaterThan(1);
    await expectNoPageOverflow(page);
    await expectNoSidewaysControls(page);
    await page.screenshot({ path: test.info().outputPath('media-tv-filters-390-dark.png') });
    await page.getByRole('button', { name: 'Filters' }).click();

    // The narrowest phone: nothing overflows, and the day is read whole beside the parts.
    await page.setViewportSize({ width: 320, height: 700 });
    await expectNoPageOverflow(page);
    await expectNoSidewaysControls(page);
    await page.setViewportSize({ width: 390, height: 844 });

    // A whole day lists one line a broadcast: on a 12-hour clock (« 9:10 PM – 10:45 PM »)
    // each hour reads on ONE line and never runs onto the title. Measured on the hours
    // themselves, never their column: a column too narrow breaks « 9:10 / PM » inside it,
    // its own box unmoved (seen on a fixed-width column, 2026-11-28).
    await page.getByRole('group', { name: 'Views' }).getByRole('button', { name: 'Day' }).click();
    const lines = page.locator('article');
    await expect(lines.first()).toBeVisible();
    const broken = await lines.evaluateAll(
      articles =>
        articles.filter(article => {
          const hours = article.querySelector<HTMLElement>('span[id] > span');
          const title = article.querySelector('button');
          if (!hours || !title) return true;
          const lineHeight = parseFloat(getComputedStyle(hours).lineHeight);
          const wrapped = [...hours.querySelectorAll('time')].some(
            time => time.getBoundingClientRect().height > lineHeight * 1.5
          );
          const onTitle =
            hours.getBoundingClientRect().right > title.getBoundingClientRect().left + 0.5;
          return wrapped || onTitle;
        }).length
    );
    expect(broken).toBe(0);
    await expectNoPageOverflow(page);
    await page.screenshot({ path: test.info().outputPath('media-tv-day-390-dark.png') });
    await page
      .getByRole('group', { name: 'Views' })
      .getByRole('button', { name: 'Evening' })
      .click();

    await page.getByRole('tab', { name: 'Cinema' }).click();
    await expect(page.getByRole('button', { name: 'Nuit Blanche', exact: true })).toBeVisible();
    await expectNoPageOverflow(page);
    await page.screenshot({
      path: test.info().outputPath('media-cinema-390-dark.png'),
      fullPage: true,
    });

    await page.getByRole('button', { name: 'Le Grand Film', exact: true }).click();
    await expect(page.getByRole('dialog').getByText('Ann Poe')).toBeVisible();
    await expectNoPageOverflow(page);
    await page.screenshot({ path: test.info().outputPath('media-film-390-dark.png') });
  });

  test('holds every mode on one line, inside its cell, at every phone width in six languages', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // Measured 2026-11-28: equal cells were narrower than the longest word — « En direct »,
    // « In diretta », « 正在播出 » on two lines at 320 px, « Prochainement », « Próximamente »
    // and « Prossimamente » running out of their cells even at 360 px. With the default font
    // and text, every switcher keeps ONE row down to the narrowest phone; an evening's two
    // parts share theirs with the day when both fit. The narrowest phones are 320 and 360,
    // the commonest 375 to 412.
    test.setTimeout(180_000);
    await authenticate({ theme: 'dark' });
    await mockApi(mediaRoutes([]));
    await page.clock.setFixedTime(NOW);
    const faults: string[] = [];
    for (const width of [320, 360, 375, 390, 412]) {
      faults.push(...(await switcherFaultsInSixLanguages(page, width, true)));
    }
    expect(faults).toEqual([]);
  });

  test('keeps every label on one line in the widest fonts a person can choose', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // Measured 2026-11-28: in a serif font, « En cartelera », « Mi lista », « In diretta »,
    // « La mia lista » wrapped at 320 px, an evening's two parts at 390 px in Italian. The
    // row gives way (a pair takes the next row, the parts leave the day's side), never a
    // label.
    test.setTimeout(240_000);
    const faults: string[] = [];
    for (const font of ['libre-baskerville', 'merriweather', 'fira-code'] as const) {
      await authenticate({ theme: 'dark', font_family: font });
      await mockApi(mediaRoutes([]));
      await page.clock.setFixedTime(NOW);
      for (const width of [320, 390]) {
        const found = await switcherFaultsInSixLanguages(page, width, false);
        faults.push(...found.map(fault => `${font} ${fault}`));
      }
      // The account's font is the page's: a journey in the fallback would prove nothing.
      await expect(page.locator('html')).toHaveAttribute('data-font', font);
      await page.screenshot({ path: test.info().outputPath(`media-modes-390-${font}.png`) });
    }
    expect(faults).toEqual([]);
  });

  test('never cuts a mode at the largest text size: the cells take two rows instead', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // Measured 2026-11-28: at the largest text a person can choose, on a 320 px phone,
    // Italian's four modes needed 20 px more than their row, the last one cut at the
    // screen's edge; two-word labels wrapped in five languages. Every label keeps one line.
    test.setTimeout(120_000);
    await authenticate({ theme: 'dark', font_size: FONT_SIZE_MAX_PX });
    await mockApi(mediaRoutes([]));
    await page.clock.setFixedTime(NOW);
    const faults: string[] = [];
    for (const width of [320, 360, 390]) {
      faults.push(...(await switcherFaultsInSixLanguages(page, width, false)));
    }
    expect(faults).toEqual([]);

    // On the narrowest phone the guide's four modes stand on two rows of two, each label on
    // one line.
    await page.setViewportSize({ width: 320, height: 700 });
    await page.goto('/it/dashboard/media');
    const modes = page.getByRole('group', { name: 'Viste' }).getByRole('button');
    await expect(modes).toHaveCount(4);
    const rows = await modes.evaluateAll(
      buttons => new Set(buttons.map(button => Math.round(button.getBoundingClientRect().top))).size
    );
    expect(rows).toBe(2);
    await page.screenshot({ path: test.info().outputPath('media-modes-320-largest-text.png') });
  });

  test('shows the cinema selection it holds whole, at every phone width in six languages', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // Measured 2026-11-28: beside the AI corner and « Filters », the selection list cut
    // « Sorties de la semaine », « Estrenos de la semana », « Uscite della settimana » up to
    // 375 px, « En cartelera » itself at 320 px. The row gives way: the two buttons take the
    // next row when the chosen label does not fit beside them.
    test.setTimeout(240_000);
    await authenticate({ theme: 'dark' });
    // With the AI corner offered, as an instance that switched it on: its button stands in
    // the same row, the narrowest the list ever gets.
    await mockApi([...mediaRoutes([]), ...aiRoutes({ paths: [], bodies: [] })]);
    await page.clock.setFixedTime(NOW);
    const cuts: string[] = [];
    for (const width of [320, 360, 390]) {
      await page.setViewportSize({ width, height: 700 });
      for (const lng of ['en', 'fr', 'de', 'es', 'it', 'zh']) {
        await page.goto(`/${lng}/dashboard/media?tab=cinema`);
        const list = page.getByRole('tabpanel').locator('select:not([aria-hidden="true"])').first();
        await expect(list).toBeVisible();
        await page.evaluate(() => document.fonts.ready);
        for (const value of ['all', 'this_week', 'still_showing', 'best_rated', 'gems']) {
          await list.selectOption(value);
          await expect(list).toHaveValue(value);
          const cut = await selectionCut(page);
          if (cut) cuts.push(`${width} ${lng} ${cut}`);
        }
        await expectNoPageOverflow(page);
      }
    }
    expect(cuts).toEqual([]);
  });

  test('the oracle of sideways controls finds a row that scrolls', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // A guard that never fails guards nothing: the very defect the owner reported (a row of
    // filters scrolling sideways over a scrollbar) is drawn on purpose, and must be found.
    await authenticate();
    await mockApi(mediaRoutes([]));
    await openMedia(page, 390, 844);
    await expect(page.getByRole('heading', { name: 'TF1' })).toBeVisible();
    expect(await sidewaysControls(page)).toEqual([]);
    await page.evaluate(() => {
      const row = document.createElement('div');
      row.className = 'proof-row';
      row.style.cssText = 'overflow-x:auto;white-space:nowrap;width:12rem';
      for (const label of ['Films', 'Series', 'Documentaries', 'Sport', 'Kids']) {
        const chip = document.createElement('button');
        chip.textContent = label;
        chip.style.cssText = 'display:inline-block;width:8rem';
        row.append(chip);
      }
      document.querySelector('[role="tabpanel"]:not([hidden])')!.prepend(row);
    });
    expect(await sidewaysControls(page)).toEqual(['proof-row']);
  });

  test('points a country no source serves to the settings', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    await mockApi([
      ...mediaRoutes([]),
      {
        url: /\/api\/v1\/media\/tv\/guide(\?.*)?$/,
        json: {
          ...guideFor('prime'),
          state: 'unavailable',
          channels: [],
          total_channels: 0,
          zone: null,
          source: null,
        },
      },
    ]);
    await openMedia(page, 1280, 900);
    await expect(page.getByText('No guide for this country')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Choose another country' })).toHaveAttribute(
      'href',
      '/en/dashboard/settings?section=media'
    );
  });

  test('keeps the header’s dock whole at its narrowest width', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    await mockApi(mediaRoutes([]));
    await openMedia(page, 1184, 800);
    // The rubric that holds Media is the row's tile for it.
    const media = page
      .locator('header nav')
      .getByRole('button', { name: 'Stay informed', exact: true });
    await expect(media).toBeVisible();
    const box = await media.boundingBox();
    expect(box).not.toBeNull();
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(1184);
    await expectNoPageOverflow(page);
    await page.screenshot({ path: test.info().outputPath('media-dock-1184.png') });
  });
});

test.describe('the list, where a film airs, and a broadcast kept in mind (lot G)', () => {
  test('keeps a cinema film in My list without TV commentary', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const state = freshState();
    await authenticate({ timezone: 'Europe/Paris' });
    await mockApi(mediaRoutes([], state));
    await openMedia(page, 1280, 900);
    await page.getByRole('tab', { name: 'Cinema' }).click();

    const bookmark = page.getByRole('button', { name: 'To watch: Nuit Blanche' });
    await expect(bookmark).toHaveAttribute('aria-pressed', 'false');
    await bookmark.click();
    await expect(bookmark).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(() => state.puts).toEqual([8]);
    await page.screenshot({
      path: test.info().outputPath('media-cinema-kept-1280-light.png'),
      fullPage: true,
    });

    await page.getByRole('button', { name: 'My list' }).click();
    await expect(page).toHaveURL(/\?tab=cinema&view=watchlist$/);
    await expect(page.getByText('1 title in your list (200 at most)')).toBeVisible();
    await expect(page.getByText('Arte, Sat, Nov 28 at 8:55 PM')).toHaveCount(0);
    await expect(page.getByRole('group', { name: 'Genres' })).toHaveCount(0);
    await expectNoAxeViolation(page);
    await page.screenshot({
      path: test.info().outputPath('media-watchlist-1280-light.png'),
      fullPage: true,
    });

    await page.getByRole('button', { name: 'Nuit Blanche', exact: true }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('heading', { name: 'On TV' })).toBeVisible();
    await expect(dialog.getByText('Arte, Saturday, November 28 at 8:55 PM')).toBeVisible();
    await expect(dialog.getByText('and 1 more broadcast')).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'To watch' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    await expectNoAxeViolation(page);
    await page.screenshot({ path: test.info().outputPath('media-film-on-tv-1280-light.png') });
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();

    // Taken out, it leaves the list; the keyboard stays on the page, never on <body>.
    const kept = page.getByRole('button', { name: 'To watch: Nuit Blanche' });
    await kept.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => state.deletes).toEqual([8]);
    await expect(page.getByText('Your list is empty')).toBeVisible();
    await expect(page.getByRole('button', { name: 'See the films at the cinema' })).toBeFocused();
    await page.screenshot({ path: test.info().outputPath('media-watchlist-empty-1280-light.png') });
  });

  test("sets a broadcast as a reminder on the person's clock and hands it to the calendar", async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const state = freshState();
    await authenticate({ timezone: 'Europe/Paris' });
    await mockApi(mediaRoutes([], state));
    // 19:00 in Paris: « Le Grand Film » starts at 21:10.
    await openMedia(page, 1280, 900, new Date('2026-11-26T18:00:00Z'));

    await page.getByRole('button', { name: 'Le Grand Film', exact: true }).click();
    const dialog = page.getByRole('dialog');
    const remind = dialog.getByRole('button', { name: 'Remind me' });
    await remind.focus();
    await page.keyboard.press('Enter');

    const status = dialog.getByRole('status');
    await expect(status).toHaveText('Reminder at 9:05 PM, 5 min before it starts');
    // The button that left handed the keyboard to the next control, in the dialog.
    await expect(dialog.getByRole('button', { name: 'Add to my calendar' })).toBeFocused();
    expect(state.reminders).toEqual([
      {
        content: 'Le Grand Film on TF1 at 9:10 PM',
        original_message: 'Le Grand Film on TF1 at 9:10 PM',
        // The exact instant: the night the clocks go back, a wall time would name two.
        trigger_at: '2026-11-26T20:05:00.000Z',
      },
    ]);
    await expectNoAxeViolation(page);
    await page.screenshot({ path: test.info().outputPath('media-reminder-1280-light.png') });

    await dialog.getByRole('button', { name: 'Add to my calendar' }).click();
    await expect(page).toHaveURL(/\/en\/dashboard\/tools\/calendar/);
  });

  test("reads the list, a film on TV and a broadcast's actions on a phone, in dark", async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ theme: 'dark', timezone: 'Europe/Paris' });
    await mockApi(mediaRoutes([], freshState([8, 7, 9])));
    await openMedia(page, 390, 844, new Date('2026-11-26T18:00:00Z'));

    await page.getByRole('button', { name: 'Le Grand Film', exact: true }).click();
    const broadcast = page.getByRole('dialog');
    await expect(broadcast.getByRole('button', { name: 'Remind me' })).toBeVisible();
    await expect(broadcast.getByRole('button', { name: 'Add to my calendar' })).toBeVisible();
    await expectNoPageOverflow(page);
    await page.screenshot({ path: test.info().outputPath('media-broadcast-actions-390-dark.png') });
    await page.keyboard.press('Escape');
    await expect(broadcast).toBeHidden();

    await page.getByRole('tab', { name: 'Cinema' }).click();
    await page.getByRole('button', { name: 'My list' }).click();
    await expect(page.getByText('3 titles in your list (200 at most)')).toBeVisible();
    await expect(page.getByText('Arte, Sat, Nov 28 at 8:55 PM')).toHaveCount(0);
    // The view chosen stays seen once its list is drawn.
    await expect(page.getByRole('button', { name: 'My list' })).toBeInViewport({ ratio: 1 });
    await expectNoPageOverflow(page);
    await expectNoAxeViolation(page);
    await page.screenshot({
      path: test.info().outputPath('media-watchlist-390-dark.png'),
      fullPage: true,
    });

    await page.getByRole('button', { name: 'Nuit Blanche', exact: true }).click();
    const film = page.getByRole('dialog');
    await expect(film.getByText('Arte, Saturday, November 28 at 8:55 PM')).toBeVisible();
    // The decision beside what it rests on: « To watch » sits with the rating, above the cast.
    const toggle = await film.getByRole('button', { name: 'To watch', exact: true }).boundingBox();
    const cast = await film.getByRole('heading', { name: 'Cast' }).boundingBox();
    expect(toggle).not.toBeNull();
    expect(cast).not.toBeNull();
    expect(toggle!.y + toggle!.height).toBeLessThan(cast!.y);
    await expectNoPageOverflow(page);
    await page.screenshot({ path: test.info().outputPath('media-film-on-tv-390-dark.png') });
    await page.keyboard.press('Escape');

    // Opened from its address, « My list » is pressed AND seen: the row brings it into view.
    await page.goto('/en/dashboard/media?tab=cinema&view=watchlist');
    const mine = page.getByRole('button', { name: 'My list' });
    await expect(mine).toHaveAttribute('aria-pressed', 'true');
    await expect(mine).toBeInViewport({ ratio: 1 });
  });
});

// --- The section's AI (lot H) ----------------------------------------------------------------

const AI_USAGE = {
  tokens_in: 812,
  tokens_out: 164,
  tokens_cache: 0,
  cost_eur: 0.0031,
  model_name: 'm',
};

/** What the page asked the AI, in order, and the bodies it sent. */
interface AiAsks {
  paths: string[];
  bodies: unknown[];
}

function tonightAnswer() {
  const [tf1, arte, france2] = [0, 4, 1].map(index => ({
    broadcast: broadcastOf(CHANNELS[index][0], index),
    channel: {
      source_id: CHANNELS[index][0],
      name: CHANNELS[index][1],
      logo_url: null,
      rank: index + 1,
    },
  }));
  return {
    usage: AI_USAGE,
    held: false,
    answer: {
      country: 'FR',
      zone: 'Europe/Paris',
      day: '2026-11-26',
      guide_state: 'ready',
      pool: 'main',
      broadcasts: [
        {
          ...tf1,
          reason: 'A homecoming told with restraint, rated 7.4 by over a thousand viewers.',
        },
        {
          ...arte,
          reason: 'A patient documentary for a quiet evening, starting right after the news.',
        },
        { ...france2, reason: 'A new episode of the series, with its familiar cast.' },
      ],
      cinema_state: 'used',
      film: {
        film: FILMS[1],
        reason: 'The best rated of the week, a sleepless night in a city that never stops.',
      },
    },
  };
}

function aiRoutes(asks: AiAsks): MockRoute[] {
  const receipts = new Map<string, object>();
  const record = async (
    route: Parameters<NonNullable<MockRoute['handler']>>[0],
    answer: unknown
  ) => {
    const request = route.request();
    asks.paths.push(new URL(request.url()).pathname);
    asks.bodies.push(request.postDataJSON());
    const body: unknown = request.postDataJSON();
    if (
      !body ||
      typeof body !== 'object' ||
      !('request_id' in body) ||
      typeof body.request_id !== 'string'
    )
      throw new Error('Missing receipt identity');
    if (!answer || typeof answer !== 'object' || !('usage' in answer))
      throw new Error('Missing original usage');
    const receipt = {
      request_id: body.request_id,
      operation: new URL(request.url()).pathname.split('/').pop(),
      state: 'succeeded',
      deadline: '2026-12-01T10:00:00Z',
      result: answer,
      result_available: true,
      original_usage: answer.usage,
      cost_known: true,
      replayed: false,
      response_origin: 'generated',
      error_code: null,
    };
    receipts.set(body.request_id, receipt);
    await route.fulfill(json(receipt));
  };
  return [
    { url: '**/api/v1/config', json: config(true, true) },
    {
      url: '**/api/v1/media/ai/metadata',
      json: {
        timeout_seconds: { tonight: 180, search: 180, why: 180, translate: 180 },
        poll_budget_seconds: 60,
      },
    },
    {
      url: /\/api\/v1\/media\/ai\/requests\/[^/]+$/,
      handler: route => {
        const id = new URL(route.request().url()).pathname.split('/').pop() ?? '';
        return route.fulfill(json({ ...receipts.get(id), replayed: true }));
      },
    },
    { url: /\/api\/v1\/media\/ai\/tonight$/, handler: route => record(route, tonightAnswer()) },
    {
      url: /\/api\/v1\/media\/ai\/why$/,
      handler: route =>
        record(route, {
          usage: AI_USAGE,
          held: false,
          answer: {
            brief:
              'A quiet drama about a man who returns home to understand his family. Rated 7.4 by over a thousand viewers, it takes its time and rewards it.',
            // Compiled from the specialised sites and TMDB (owner request 2026-12-05).
            reception: [
              {
                text: 'The Critic praises its restraint and its two leads.',
                page: 1,
                quote: 'a film of rare restraint',
              },
            ],
            anecdotes: [
              {
                text: 'Shot in the director’s home village in twenty days.',
                page: 2,
                quote: 'shot in twenty days in the village',
              },
            ],
            career: 'A documentary maker who came to fiction late, Jane Doe films families.',
            careers: [
              {
                tmdb_id: 9001,
                name: 'Jane Doe',
                role: 'director',
                works: [
                  {
                    kind: 'movie',
                    tmdb_id: 9101,
                    title: 'The Harbour',
                    year: 2021,
                    rating: 7.1,
                    votes: 820,
                    role: 'director',
                  },
                ],
                works_total: 4,
              },
            ],
            tips: ['Watch it in its original version.'],
            sources: [
              {
                number: 1,
                site: 'The Critic',
                kind: 'critic',
                url: 'https://critic.example/review',
                title: 'A review',
                read: 'page',
              },
              {
                number: 2,
                site: 'The Reference',
                kind: 'reference',
                url: 'https://reference.example/film',
                title: 'The film',
                read: 'excerpt',
              },
            ],
            research: 'used',
          },
        }),
    },
    {
      url: /\/api\/v1\/media\/ai\/translate$/,
      handler: route =>
        record(route, {
          usage: AI_USAGE,
          held: true,
          answer: {
            text: 'A man returns to the town of his childhood to understand what drove his family apart.',
            source_language: 'fr',
          },
        }),
    },
    {
      url: /\/api\/v1\/media\/ai\/search$/,
      handler: route => {
        const body = route.request().postDataJSON() as { tab: string };
        return record(
          route,
          body.tab === 'cinema'
            ? {
                usage: AI_USAGE,
                held: false,
                answer: {
                  tab: 'cinema',
                  tv: null,
                  cinema: { view: 'this_week', genres: [35] },
                  unmatched: 0,
                },
              }
            : {
                usage: AI_USAGE,
                held: false,
                answer: {
                  tab: 'tv',
                  tv: {
                    view: 'prime',
                    day: null,
                    genres: ['documentary'],
                    slices: [],
                    channels: [{ source_id: 'Arte.fr', name: 'Arte' }],
                    search: null,
                  },
                  cinema: null,
                  unmatched: 1,
                },
              }
        );
      },
    },
    // Each film's own page, its synopsis written in another language than the reader's: the
    // translation is offered (a page answering for another film would never be shown).
    {
      url: /\/api\/v1\/media\/cinema\/films\/\d+$/,
      handler: async route => {
        const tmdbId = Number(new URL(route.request().url()).pathname.split('/').pop());
        await route.fulfill(json({ ...detailOf(tmdbId), overview_language: 'fr' }));
      },
    },
  ];
}

test.describe('the section s AI (lot H)', () => {
  test('suggests tonight with reasons and cost, and opens a pick with why to watch it', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const asks: AiAsks = { paths: [], bodies: [] };
    await authenticate();
    await mockApi([...mediaRoutes([]), ...aiRoutes(asks)]);
    await openMedia(page, 1280, 900);

    // The AI waits behind its button beside the search: folded, it takes no room, and
    // tonight's answer is drawn only once asked.
    const card = page.getByRole('region', { name: 'Tonight for me' });
    await expect(card).toHaveCount(0);
    await expect(page.getByRole('textbox', { name: 'Ask in your own words' })).toBeHidden();
    await page.getByRole('button', { name: 'Ask in your own words' }).click();
    await page.getByRole('button', { name: 'Suggest my evening' }).click();
    await expect(
      card.getByText('A homecoming told with restraint', { exact: false })
    ).toBeVisible();
    await expect(card.getByText('On the main channels')).toBeVisible();
    await expect(card.getByText(/976 tokens/)).toBeVisible();
    // The answer took the place of the button: the keyboard is on its first pick.
    await expect(card.getByRole('button', { name: 'Le Grand Film', exact: true })).toBeFocused();
    // The guide runs on Paris time, the reader on UTC: the card names the guide's clock.
    await expect(card.getByText(/^Time zone: /)).toBeVisible();
    expect(asks.paths).toEqual(['/api/v1/media/ai/tonight']);
    await expectNoAxeViolation(page);
    await page.screenshot({ path: test.info().outputPath('media-ai-tonight-1280-light.png') });

    // A TV pick opens its broadcast in the TV tab; « why watch it » says why, and its cost.
    await card.getByRole('button', { name: 'Le Grand Film', exact: true }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('heading', { name: 'Le Grand Film' })).toBeVisible();
    await dialog.getByRole('button', { name: 'Why watch it?' }).click();
    const brief = dialog.getByRole('region', { name: 'Why watch it' });
    await expect(brief).toContainText('A quiet drama about a man');
    await expect(brief).toBeFocused();
    await expect(brief.getByText(/976 tokens/)).toBeVisible();
    // What the critics say and the anecdotes, each beside its site; who is behind the camera,
    // their other works opening TMDB's pages; tips (owner request 2026-12-05).
    const critics = brief.getByRole('region', { name: 'What the critics say' });
    await expect(critics.getByRole('link', { name: /The Critic/ })).toHaveAttribute(
      'href',
      'https://critic.example/review'
    );
    await expect(brief.getByRole('region', { name: 'Anecdotes' })).toContainText('twenty days');
    const makers = brief.getByRole('region', { name: 'Behind the camera' });
    await expect(makers.getByRole('link', { name: /The Harbour/ })).toHaveAttribute(
      'href',
      'https://www.themoviedb.org/movie/9101'
    );
    await expect(makers.getByText('and 3 more on TMDB')).toBeVisible();
    await expect(brief.getByRole('region', { name: 'Make the most of it' })).toBeVisible();
    expect(await brief.evaluate(node => node.scrollWidth <= node.clientWidth + 1)).toBe(true);
    expect(asks.bodies.at(-1)).toEqual({
      channel: 'TF1.fr',
      start: UTC(20, 10),
      request_id: expect.stringMatching(/^[a-f0-9-]{36}$/),
    });
    await page.screenshot({ path: test.info().outputPath('media-ai-why-1280-light.png') });
    await keepShot(brief, 'media-why-1280.png');
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();

    // The film pick opens its page in the cinema tab, its foreign synopsis translatable.
    await card.getByRole('button', { name: 'Nuit Blanche', exact: true }).click();
    await expect(page.getByRole('tab', { name: 'Cinema', includeHidden: true })).toHaveAttribute(
      'aria-selected',
      'true'
    );
    const film = page.getByRole('dialog');
    const translate = film.getByRole('button', { name: 'Translate into English' });
    await translate.click();
    await expect(
      film.getByText('A man returns to the town of his childhood', { exact: false })
    ).toBeVisible();
    await expect(film.getByText('Already written: nothing spent.')).toBeVisible();
    await expect(film.getByRole('button', { name: 'Show the original' })).toBeFocused();
    await page.screenshot({ path: test.info().outputPath('media-ai-translate-1280-light.png') });
  });

  test('sets the filters from plain words, shown and editable, on both tabs', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const asks: AiAsks = { paths: [], bodies: [] };
    await authenticate();
    await mockApi([...mediaRoutes([]), ...aiRoutes(asks)]);
    await openMedia(page, 1280, 900);

    const tv = page.getByRole('tabpanel', { name: 'TV', exact: true });
    await tv.getByRole('button', { name: 'Ask in your own words' }).click();
    await tv
      .getByRole('textbox', { name: 'Ask in your own words' })
      .fill('a documentary tonight on Arte');
    await tv.getByRole('button', { name: 'Ask LIA' }).click();
    const said = tv.getByRole('status').filter({ hasText: 'Filters set from your words' });
    await expect(said).toBeVisible();
    await expect(said).toContainText('976 tokens');
    await expect(tv.getByText('1 thing you asked for has no filter on this page.')).toBeVisible();
    // What the words set is SHOWN under the bar, the panel closed: nobody opens it to
    // find out why the list is short; the button counts them.
    const applied = tv.getByRole('group', { name: 'Filters applied' });
    const arte = applied.getByRole('button', { name: 'Remove the filter Arte' });
    await expect(arte).toBeVisible();
    await expect(
      applied.getByRole('button', { name: 'Remove the filter Documentary' })
    ).toBeVisible();
    await expect(tv.getByRole('button', { name: /^Filters/ })).toContainText('2');
    expect(asks.bodies.at(-1)).toEqual({
      text: 'a documentary tonight on Arte',
      tab: 'tv',
      request_id: expect.stringMatching(/^[a-f0-9-]{36}$/),
    });
    await page.screenshot({
      path: test.info().outputPath('media-ai-search-tv-1280-light.png'),
      fullPage: true,
    });

    // Editable: the named channel taken away, the keyboard goes to the next filter applied.
    await arte.focus();
    await page.keyboard.press('Enter');
    await expect(applied.getByRole('button', { name: 'Remove the filter Arte' })).toHaveCount(0);
    await expect(
      applied.getByRole('button', { name: 'Remove the filter Documentary' })
    ).toBeFocused();
    // Open, the panel shows the same choices pressed.
    await tv.getByRole('button', { name: /^Filters/ }).click();
    await expect(
      tv.getByRole('group', { name: 'Genres' }).getByRole('button', { name: 'Documentary' })
    ).toHaveAttribute('aria-pressed', 'true');
    await expect(
      tv.getByRole('group', { name: 'Channels' }).getByRole('button', { name: 'All' })
    ).toHaveAttribute('aria-pressed', 'true');

    await page.getByRole('tab', { name: 'Cinema' }).click();
    const cinema = page.getByRole('tabpanel', { name: 'Cinema' });
    await cinema.getByRole('button', { name: 'Ask in your own words' }).click();
    await cinema
      .getByRole('textbox', { name: 'Ask in your own words' })
      .fill('a comedy out this week');
    await cinema.getByRole('button', { name: 'Ask LIA' }).click();
    // The selection the words named, and their genre among what is applied.
    await expect(cinema.getByLabel('Selection')).toHaveValue('this_week');
    await expect(
      cinema
        .getByRole('group', { name: 'Filters applied' })
        .getByRole('button', { name: 'Remove the filter Comédie' })
    ).toBeVisible();
    await expectNoAxeViolation(page);
  });

  test('reads tonight and a search on a phone, in dark, without overflowing', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // The account's theme decides, never the system's: dark is asked of the account.
    await authenticate({ theme: 'dark' });
    await mockApi([...mediaRoutes([]), ...aiRoutes({ paths: [], bodies: [] })]);
    await openMedia(page, 390, 844);
    await expect(page.locator('html')).toHaveClass(/\bdark\b/);

    const card = page.getByRole('region', { name: 'Tonight for me' });
    await page.getByRole('button', { name: 'Ask in your own words' }).click();
    await page.getByRole('button', { name: 'Suggest my evening' }).click();
    await expect(card.getByText('The best rated of the week', { exact: false })).toBeVisible();
    // A phone reads the evening as rows: each pick's picture beside its words, never above.
    const rows = await card.getByRole('listitem').evaluateAll(items =>
      items.map(item => {
        const picture = item.firstElementChild!.getBoundingClientRect();
        const title = item.querySelector('h3')!.getBoundingClientRect();
        return { pictureRight: picture.right, titleLeft: title.left, height: item.clientHeight };
      })
    );
    expect(rows).toHaveLength(4);
    for (const row of rows) {
      expect(row.titleLeft).toBeGreaterThanOrEqual(row.pictureRight);
      // A row, not a card: well under a phone's third.
      expect(row.height).toBeLessThan(260);
    }
    await expectNoPageOverflow(page);
    await expectNoAxeViolation(page);
    await page.screenshot({
      path: test.info().outputPath('media-ai-tonight-390-dark.png'),
      fullPage: true,
    });

    const tv = page.getByRole('tabpanel', { name: 'TV', exact: true });
    await tv
      .getByRole('textbox', { name: 'Ask in your own words' })
      .fill('a documentary tonight on Arte');
    await tv.getByRole('button', { name: 'Ask LIA' }).click();
    await expect(
      tv.getByRole('status').filter({ hasText: 'Filters set from your words' })
    ).toBeVisible();
    await expectNoPageOverflow(page);
    await expectNoSidewaysControls(page);
    await page.screenshot({ path: test.info().outputPath('media-ai-search-390-dark.png') });
  });

  test('draws no AI control where the operator switched it off, though the deployment ships it', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const switchedOff = config(true, true);
    switchedOff.capabilities.media_ai.enabled = false;
    await authenticate();
    await mockApi([
      ...mediaRoutes([]),
      { url: '**/api/v1/config', json: switchedOff },
      // A synopsis in French for a reader in English: with the AI, it would be translatable.
      {
        url: /\/api\/v1\/media\/cinema\/films\/\d+$/,
        handler: async route => {
          const tmdbId = Number(new URL(route.request().url()).pathname.split('/').pop());
          await route.fulfill(json({ ...detailOf(tmdbId), overview_language: 'fr' }));
        },
      },
    ]);
    await openMedia(page, 1280, 900);
    await expect(page.getByRole('heading', { name: 'TF1' })).toBeVisible();

    await expect(page.getByRole('region', { name: 'Tonight for me' })).toHaveCount(0);
    await expect(page.getByRole('textbox', { name: 'Ask in your own words' })).toHaveCount(0);
    // Not even the button that would open the AI's corner.
    await expect(page.getByRole('button', { name: 'Ask in your own words' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Suggest my evening' })).toHaveCount(0);
    // A broadcast described in French: neither « why » nor a translation is offered.
    await page.getByRole('button', { name: 'Le Grand Film', exact: true }).click();
    const broadcast = page.getByRole('dialog');
    await expect(broadcast.getByRole('heading', { name: 'Le Grand Film' })).toBeVisible();
    await expect(broadcast.getByRole('button', { name: 'Why watch it?' })).toHaveCount(0);
    await expect(broadcast.getByRole('button', { name: /^Translate into/ })).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(broadcast).toBeHidden();

    await page.getByRole('tab', { name: 'Cinema' }).click();
    await expect(page.getByRole('textbox', { name: 'Ask in your own words' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Nuit Blanche', exact: true }).click();
    const film = page.getByRole('dialog');
    await expect(
      film.getByText('Un homme revient dans la ville de son enfance', { exact: false })
    ).toBeVisible();
    await expect(film.getByRole('button', { name: 'Why watch it?' })).toHaveCount(0);
    await expect(film.getByRole('button', { name: /^Translate into/ })).toHaveCount(0);
  });
});

// --- Films by the director (ADR-401 amendment 2026-12-17) ---------------------------------------

/** The director's works, the latest first: the film shown, another film, a series, older films. */
function makersAnswer(current: number) {
  const works = [
    { kind: 'movie', tmdb_id: 8, title: 'Nuit Blanche', release_date: '2027-03-10' },
    { kind: 'movie', tmdb_id: current, title: 'Le Grand Film', release_date: '2026-11-25' },
    {
      kind: 'tv',
      tmdb_id: 90,
      title: 'Une Série Longue Au Titre Qui Ne Tient Pas Sur Une Ligne',
      release_date: '2019-04-02',
    },
    ...Array.from({ length: 14 }, (_, index) => ({
      kind: 'movie',
      tmdb_id: 200 + index,
      title: `Film ancien ${index + 1}`,
      release_date: `${2010 - index}-06-01`,
    })),
  ].map((work, index) => ({
    ...work,
    genres: work.kind === 'tv' ? ['Crime'] : ['Drame', 'Thriller'],
    poster_url: `${picture(index % PALETTE.length)}?poster=1`,
    role: work.kind === 'tv' ? 'creator' : 'director',
    current: work.kind === 'movie' && work.tmdb_id === current,
  }));
  return {
    makers: [
      {
        tmdb_id: 501,
        name: 'Jane Doe',
        role: 'director',
        photo_url: null,
        status: 'used',
        works,
        total: works.length,
        truncated: false,
      },
    ],
  };
}

/** The makers' reads the page asked for, counted: a fold reopened reads nothing again. */
function makersRoutes(reads: { count: number }): MockRoute[] {
  return [
    {
      url: /\/api\/v1\/media\/works\/movie\/\d+\/makers(\?.*)?$/,
      handler: route => {
        reads.count += 1;
        const current = Number(/\/works\/movie\/(\d+)\//.exec(route.request().url())?.[1]);
        return route.fulfill(json(makersAnswer(current)));
      },
    },
    // Each film its own sheet: the one a poster opens replaces the one shown.
    {
      url: /\/api\/v1\/media\/cinema\/films\/\d+$/,
      handler: route => {
        const id = Number(/\/films\/(\d+)$/.exec(route.request().url())?.[1]);
        return route.fulfill(json(detailOf(id)));
      },
    },
  ];
}

test.describe('Films by the director', () => {
  for (const width of [320, 390, 1280]) {
    test(`lists the director's works in the film's sheet, and opens another in its place @ ${width}px`, async ({
      page,
      authenticate,
      mockApi,
    }) => {
      await authenticate();
      const reads = { count: 0 };
      await mockApi([...mediaRoutes([], freshState()), ...makersRoutes(reads)]);
      await openMedia(page, width, 844);
      await page.getByRole('tab', { name: 'Cinema' }).click();
      await page.getByRole('button', { name: 'Le Grand Film', exact: true }).click();
      const sheet = page.getByRole('dialog');

      // A fold, closed on arrival: nothing is read before it opens.
      const shelf = sheet
        .locator('details')
        .filter({ has: page.locator('summary').getByText('Films by the director') });
      const toggle = shelf.locator('summary');
      await expect(shelf.getByRole('heading', { name: 'Jane Doe' })).toHaveCount(0);
      expect(reads.count).toBe(0);
      await toggle.click();

      await expect(shelf.getByRole('heading', { name: 'Jane Doe' })).toBeVisible();
      expect(reads.count).toBe(1);
      await expect(shelf.getByText('17 works')).toBeVisible();
      // The film shown is marked and opens nothing; the latest twelve, then the others.
      await expect(shelf.getByText('This film')).toBeVisible();
      await expect(shelf.getByRole('button', { name: 'Le Grand Film' })).toHaveCount(0);
      await expect(shelf.getByRole('article')).toHaveCount(12);
      await expect(shelf.getByText('2027 · Drame and Thriller')).toBeVisible();
      await expectNoPageOverflow(page);
      const scan = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
      expect(scan.violations).toEqual([]);
      await keepShot(sheet, `media-makers-${width}.png`);
      await keepShot(shelf.getByRole('article').first(), `media-makers-poster-${width}.png`);
      await keepShot(shelf.getByRole('article').nth(1), `media-makers-current-${width}.png`);
      await keepShot(shelf.getByRole('article').nth(2), `media-makers-series-${width}.png`);
      if (width === 390) {
        // The shelf reads in each theme a person can choose (evidence, not an oracle).
        for (const theme of ['dark', 'oled'] as const) {
          await page.evaluate(value => {
            document.documentElement.classList.add('dark');
            document.documentElement.toggleAttribute('data-oled', value === 'oled');
          }, theme);
          await keepShot(sheet, `media-makers-${width}-${theme}.png`);
          await keepShot(shelf.getByRole('article').nth(1), `media-makers-current-${theme}.png`);
        }
        await page.evaluate(() => {
          document.documentElement.classList.remove('dark');
          document.documentElement.removeAttribute('data-oled');
        });
      }

      await shelf.getByRole('button', { name: 'Show the 5 others' }).click();
      await expect(shelf.getByRole('article')).toHaveCount(17);

      // It folds, and reopens on what was read, the others still drawn (owner request).
      await toggle.click();
      await expect(shelf.getByRole('heading', { name: 'Jane Doe' })).toBeHidden();
      await toggle.click();
      await expect(shelf.getByRole('article')).toHaveCount(17);
      await expect(shelf.getByRole('heading', { name: 'Jane Doe' })).toBeVisible();
      expect(reads.count).toBe(1);

      await shelf.getByRole('button', { name: 'Nuit Blanche' }).click();
      // The film opened takes the sheet's place: its title, from the sheet's top.
      await expect(sheet.getByRole('heading', { level: 2, name: 'Nuit Blanche' })).toBeFocused();
      expect(await sheet.evaluate(node => node.scrollTop)).toBe(0);
      await keepShot(sheet, `media-makers-opened-${width}.png`);
    });
  }
});
