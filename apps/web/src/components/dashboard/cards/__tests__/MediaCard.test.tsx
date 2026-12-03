/**
 * MediaCard — tonight on the person's screens, on the home (Media, lot I).
 *
 * The section's own picks shown as they are, each broadcast a link opening ITSELF on the Media
 * page (its dialog, over the prime view or the day), the film the cinema's best rated. Each
 * source says why it has nothing: a guide being prepared or not published, an evening already
 * over, a cinema with nothing rated enough or that could not be read (one the instance does not
 * serve says nothing), a list that could not be read; a count the guide cannot give is « at
 * least ». Hours are the guide's, its clock named only when it is not the reader's and an hour is
 * shown. The section's one verdict hides the card when the operator switched it off.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, within } from '@testing-library/react';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { airing, broadcast, channel, film } from '@/components/media/__tests__/fixtures';
import type { CardSection, MediaData } from '@/types/briefing';
import { MEDIA_CLOCK_STEP_MS } from '@/components/media/media-chrome';

const { account, app } = vi.hoisted(() => ({
  account: { timezone: 'Europe/Paris' },
  app: { config: null as null | { features: { media_enabled: boolean } } },
}));

vi.mock('react-i18next', () => {
  const t = (key: string, options?: Record<string, unknown>) =>
    options && Object.keys(options).length > 0 ? `${key}${JSON.stringify(options)}` : key;
  const i18n = { language: 'fr', changeLanguage: vi.fn() };
  return { useTranslation: () => ({ t, i18n }) };
});
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: account }) }));
vi.mock('@/hooks/useAppConfig', async importOriginal => ({
  ...(await importOriginal<typeof import('@/hooks/useAppConfig')>()),
  useAppConfig: () => ({ config: app.config }),
}));

import { MediaCard } from '../MediaCard';

const KEY = 'dashboard.briefing.cards.media';
const props = { isRefreshing: false, onRefresh: () => {}, staggerIndex: 0 };

/** A kept film airing in the card's own evening (Paris, the 26th, 20:55). */
const tonightAiring = airing({
  broadcast: broadcast({
    channel_id: 'Arte.fr',
    title: 'Le Grand Film',
    start_at: '2026-11-26T19:55:00Z',
    stop_at: '2026-11-26T21:55:00Z',
  }),
  channel: channel({ source_id: 'Arte.fr', name: 'Arte' }),
});

function data(over: Partial<MediaData> = {}): MediaData {
  return {
    country: 'FR',
    zone: 'Europe/Paris',
    day: '2026-11-26',
    guide_state: 'ready',
    pool: 'main',
    broadcasts: [{ broadcast: broadcast(), channel: channel() }],
    cinema_state: 'used',
    film: film(),
    kept_state: 'nothing_kept',
    kept: [],
    kept_found: 0,
    kept_exact: true,
    ...over,
  };
}

function section(
  payload: MediaData | null,
  status: CardSection['status'] = 'ok'
): CardSection<MediaData> {
  return {
    status,
    data: payload,
    generated_at: '2026-11-26T18:00:00Z',
    error_code: null,
    error_message: null,
    from_cache: false,
    stale_generated_at: null,
    last_attempt_at: null,
  };
}

function renderCard(payload: MediaData | null, status: CardSection['status'] = 'ok') {
  return renderWithProviders(<MediaCard section={section(payload, status)} {...props} />);
}

/** The Media page address a link opens: its path and what its query names. */
function opened(link: HTMLElement) {
  const url = new URL(link.getAttribute('href') ?? '', 'https://lia.example');
  return { path: url.pathname, query: Object.fromEntries(url.searchParams) };
}

describe('MediaCard', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-11-26T19:00:00Z'));
  });
  afterEach(() => vi.useRealTimers());
  it('draws nothing for a bundle cached before the card existed', () => {
    const { container } = renderWithProviders(<MediaCard {...props} />);

    expect(container).toBeEmptyDOMElement();
  });

  it('draws nothing once the operator switched the section off, its cached copy included', () => {
    app.config = { features: { media_enabled: false } };
    try {
      const { container } = renderCard(data());

      expect(container).toBeEmptyDOMElement();
    } finally {
      app.config = null;
    }
  });

  it('opens each pick itself, over the prime view of its day', () => {
    renderCard(data());

    const pick = screen.getByRole('link', { name: new RegExp(`^${KEY}\\.open_broadcast`) });
    expect(opened(pick)).toEqual({
      path: '/fr/dashboard/media',
      query: { view: 'prime', day: '2026-11-26', channel: 'TF1.fr', at: '2026-11-26T20:10:00Z' },
    });
    expect(pick).toHaveAccessibleName(/"title":"Le Grand Film","channel":"TF1"/);
    expect(within(pick).getByText('Le Grand Film')).toBeInTheDocument();
  });

  it('says the hours on the guide s clock, named, for a reader on another', () => {
    account.timezone = 'America/Montreal';
    try {
      renderCard(data());

      // 20:10 UTC is 21:10 in Paris (the guide), 15:10 in Montreal (the reader).
      const pick = screen.getByRole('link', { name: new RegExp(`^${KEY}\\.open_broadcast`) });
      expect(pick).toHaveAccessibleName(/"time":"21:10"/);
      expect(screen.getByText(/^media\.tv\.zone/)).toBeInTheDocument();
    } finally {
      account.timezone = 'Europe/Paris';
    }
  });

  it('names no clock when the card shows no hour', () => {
    account.timezone = 'America/Montreal';
    try {
      renderCard(data({ guide_state: 'preparing', day: null, broadcasts: [], pool: null }));

      expect(screen.queryByText(/^media\.tv\.zone/)).toBeNull();
    } finally {
      account.timezone = 'Europe/Paris';
    }
  });

  it('names the guide s clock only when it is not the reader s', () => {
    renderCard(data());

    expect(screen.queryByText(/^media\.tv\.zone/)).toBeNull();
  });

  it('opens the exact cinema film, its rating said in its name', () => {
    renderCard(data());

    const pick = screen.getByRole('link', {
      name: `${KEY}.open_film_rated{"title":"Le Film","rating":"7,4"}`,
    });
    expect(opened(pick)).toEqual({
      path: '/fr/dashboard/media',
      query: { tab: 'cinema', view: 'best_rated', film: '7' },
    });
    expect(within(pick).getByText('media.cinema.film.rating{"rating":"7,4"}')).toBeInTheDocument();
  });

  it('names a film with no rating by its title alone', () => {
    renderCard(data({ film: film({ vote_average: null }) }));

    expect(
      screen.getByRole('link', { name: `${KEY}.open_film{"title":"Le Film"}` })
    ).toBeInTheDocument();
  });

  it('lists the kept films airing tonight under a heading naming them, each opening itself', () => {
    renderCard(data({ kept_state: 'used', kept: [tonightAiring], kept_found: 3 }));

    const block = screen.getByRole('region', { name: `${KEY}.from_list` });
    const kept = within(block).getByRole('link', { name: /"channel":"Arte"/ });
    expect(opened(kept)).toEqual({
      path: '/fr/dashboard/media',
      query: { view: 'day', day: '2026-11-26', channel: 'Arte.fr', at: '2026-11-26T19:55:00Z' },
    });
    expect(within(block).getByRole('heading', { name: `${KEY}.from_list` })).toBeInTheDocument();
    expect(within(block).getByText(`${KEY}.kept_more{"count":2}`)).toBeInTheDocument();
  });

  it('states what a guide still identifying found as at least', () => {
    renderCard(
      data({ kept_state: 'used', kept: [tonightAiring], kept_found: 4, kept_exact: false })
    );

    expect(screen.getByText(`${KEY}.kept_at_least{"count":3}`)).toBeInTheDocument();
    expect(screen.queryByText(new RegExp(`${KEY}\\.kept_more`))).toBeNull();
  });

  it('claims nothing more when all it found is shown', () => {
    renderCard(
      data({ kept_state: 'used', kept: [tonightAiring], kept_found: 1, kept_exact: false })
    );

    expect(screen.queryByText(new RegExp(`${KEY}\\.kept_(more|at_least)`))).toBeNull();
  });

  it.each([
    ['empty', `${KEY}.kept_empty`],
    ['unavailable', `${KEY}.kept_unavailable`],
  ] as const)('says why the list has nothing tonight (%s)', (state, said) => {
    renderCard(data({ kept_state: state, kept_exact: state === 'empty' }));

    expect(screen.getByText(said)).toBeInTheDocument();
  });

  it('says nothing of a list the person does not keep', () => {
    renderCard(data());

    expect(screen.queryByText(`${KEY}.from_list`)).toBeNull();
  });

  it.each([
    ['preparing', `${KEY}.guide_preparing`],
    ['unavailable', `${KEY}.guide_unavailable`],
  ] as const)('says why the guide gives no pick (%s)', (state, said) => {
    renderCard(data({ guide_state: state, day: null, broadcasts: [], pool: null }));

    expect(screen.getByText(said)).toBeInTheDocument();
  });

  it('says an evening already over apart from a guide that could not be read', () => {
    renderCard(data({ broadcasts: [], pool: null }));

    expect(screen.getByText(`${KEY}.guide_over`)).toBeInTheDocument();
  });

  it.each([
    ['unavailable', `${KEY}.cinema_unavailable`],
    ['empty', `${KEY}.cinema_empty`],
  ] as const)('says why the cinema offers no film (%s)', (state, said) => {
    renderCard(data({ cinema_state: state, film: null }));

    expect(screen.getByText(said)).toBeInTheDocument();
  });

  it('says nothing of a cinema the instance does not serve', () => {
    renderCard(data({ cinema_state: 'disabled', film: null }));

    expect(screen.queryByText(new RegExp(`${KEY}\\.(cinema|at_cinema)`))).toBeNull();
  });

  it('shows its empty state for an evening read whole with nothing in it', () => {
    renderCard(null, 'empty');

    expect(screen.getByText(`${KEY}.empty`)).toBeInTheDocument();
  });

  it('puts a kept airing first and shows it only once when it is also a pick', () => {
    renderCard(
      data({
        kept_state: 'used',
        kept: [tonightAiring],
        kept_found: 1,
        broadcasts: [tonightAiring, { broadcast: broadcast(), channel: channel() }],
      })
    );
    const links = screen.getAllByRole('link', { name: new RegExp(`^${KEY}\\.open_broadcast`) });
    expect(links).toHaveLength(2);
    expect(links[0]).toHaveAccessibleName(/"channel":"Arte"/);
    expect(opened(links[0]).query.view).toBe('day');
  });

  it('explains the selection and exposes the synopsis, genre, duration and end time', () => {
    renderCard(data({ pool: 'favorites' }));
    const pick = screen.getByRole('link', { name: new RegExp(`^${KEY}\\.open_broadcast`) });
    expect(screen.getByRole('heading', { name: 'media.ai.tonight.from_favorites' })).toBeVisible();
    expect(pick).toHaveAccessibleDescription(/Un homme revient/);
    expect(within(pick).getByText('media.tv.genres.movie')).toBeVisible();
    expect(within(pick).getByText('23:00')).toBeVisible();
    expect(
      within(pick).getByText('media.duration.hours_minutes{"hours":1,"minutes":"50"}')
    ).toBeVisible();
  });

  it('uses the image proxy and preserves the programme when its picture fails', () => {
    renderCard(
      data({
        broadcasts: [
          {
            broadcast: broadcast({ image_url: '/api/v1/media/images/test' }),
            channel: channel(),
          },
        ],
      })
    );
    const pick = screen.getByRole('link', { name: new RegExp(`^${KEY}\\.open_broadcast`) });
    const img = pick.querySelector('img');
    expect(img).toHaveAttribute('src', '/api/v1/media/images/test?variant=row');
    expect(img).toHaveAttribute('alt', '');
    if (!img) throw new Error('Expected the programme image');
    fireEvent.error(img);
    expect(pick.querySelector('img')).toBeNull();
    expect(pick).toHaveAccessibleName(/Le Grand Film/);
  });

  it('advances a cached programme from upcoming to on air to ended without losing focus', () => {
    renderCard(data());
    const pick = screen.getByRole('link', { name: new RegExp(`^${KEY}\\.open_broadcast`) });
    pick.focus();
    expect(screen.queryByText(`${KEY}.on_air`)).toBeNull();
    act(() => {
      vi.setSystemTime(new Date('2026-11-26T20:30:00Z'));
      vi.advanceTimersByTime(MEDIA_CLOCK_STEP_MS);
    });
    expect(within(pick).getByText(`${KEY}.on_air`)).toBeVisible();
    act(() => {
      vi.setSystemTime(new Date('2026-11-26T22:00:00Z'));
      vi.advanceTimersByTime(MEDIA_CLOCK_STEP_MS);
    });
    expect(within(pick).getByText(`${KEY}.ended`)).toBeVisible();
    expect(screen.queryByText(`${KEY}.on_air`)).toBeNull();
    expect(pick).toHaveFocus();
  });

  it('offers the current guide, personal list and media preferences even with unavailable sources', () => {
    renderCard(
      data({ guide_state: 'unavailable', broadcasts: [], film: null, cinema_state: 'unavailable' })
    );
    expect(opened(screen.getByRole('link', { name: `${KEY}.open_guide` })).query).toEqual({
      view: 'prime',
    });
    expect(
      opened(screen.getByRole('link', { name: 'media.cinema.views.watchlist' })).query
    ).toEqual({ tab: 'cinema', view: 'watchlist' });
    expect(screen.getByRole('link', { name: `${KEY}.preferences` })).toHaveAttribute(
      'href',
      '/fr/dashboard/settings?section=media'
    );
  });
});
