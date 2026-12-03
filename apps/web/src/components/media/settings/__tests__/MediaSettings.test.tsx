/**
 * The « Média » settings section, through the real hooks and query layer (only the
 * HTTP client, the configuration and the toaster are replaced): what it shows of the
 * person's choices, the one field each change sends, the record under the
 * operator's switch, and what a failure puts back. The i18n stub writes a key with
 * its parameters, so that two channels or two countries can be told apart.
 */
import { act } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type { CinemaGenre, MediaPreferences, TvChannels } from '@/types/media';
import { preferences } from '../../__tests__/fixtures';

const { get, patch, toastError, stub, appConfig } = vi.hoisted(() => ({
  get: vi.fn(),
  patch: vi.fn(),
  toastError: vi.fn(),
  stub: {
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key}${JSON.stringify(options)}` : key,
    i18n: { language: 'fr', changeLanguage: () => undefined, getResourceBundle: () => ({}) },
  },
  appConfig: { open: true },
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { ...original.default, get, patch } };
});
vi.mock('react-i18next', () => ({
  useTranslation: () => stub,
  Trans: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock('@/i18n/client', () => ({ useTranslation: () => stub }));
vi.mock('sonner', () => ({ toast: { error: toastError, success: vi.fn() } }));
// The configuration is an input of the section (the operator's switch), not what is tested.
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: { media_enabled: true },
      capabilities: { media: { enabled: appConfig.open, family: 'media' } },
    },
    loading: false,
    error: null,
  }),
}));

import { MediaSettings } from '../MediaSettings';

let held: MediaPreferences;
let channels: TvChannels;
let preferencesRead: () => Promise<MediaPreferences>;
let genresRead: () => Promise<CinemaGenre[]>;

/** The cinema's genres as TMDB names them in the reader's language. */
const GENRES: CinemaGenre[] = [
  { id: 18, name: 'Drame' },
  { id: 35, name: 'Comédie' },
  { id: 27, name: 'Horreur' },
];

/** The endpoints the section was asked, in order. */
function asked(): string[] {
  return get.mock.calls.map(([endpoint]) => String(endpoint));
}

function channelList(): TvChannels {
  return {
    country: 'FR',
    zone: 'Europe/Paris',
    state: 'ready',
    channels: [
      { source_id: 'TF1.fr', name: 'TF1', logo_url: null, rank: 1 },
      { source_id: 'France2.fr', name: 'France 2', logo_url: null, rank: 2 },
      { source_id: 'M6.fr', name: 'M6', logo_url: null, rank: 6 },
    ],
    source: { name: 'xmltvfr.fr', url: 'https://xmltvfr.fr/' },
  };
}

function patches(): unknown[] {
  return patch.mock.calls.map(([, body]) => body);
}

function renderSection() {
  return renderWithProviders(<MediaSettings lng="fr" />);
}

beforeEach(() => {
  get.mockReset();
  patch.mockReset();
  toastError.mockReset();
  appConfig.open = true;
  held = preferences({
    countries: [
      { code: 'FR', zone: 'Europe/Paris' },
      { code: 'DE', zone: 'Europe/Berlin' },
    ],
    favorite_channels: ['TF1.fr'],
  });
  channels = channelList();
  preferencesRead = () => Promise.resolve(held);
  genresRead = () => Promise.resolve(GENRES);
  get.mockImplementation((endpoint: string) => {
    if (endpoint === '/media/preferences') return preferencesRead();
    if (endpoint === '/media/tv/channels') return Promise.resolve(channels);
    if (endpoint === '/media/cinema/genres') return genresRead();
    if (endpoint === '/media/stream/genres')
      return Promise.resolve({ movie: GENRES, tv: [{ id: 18, name: 'Séries dramatiques' }] });
    if (endpoint === '/media/stream/platforms')
      return Promise.resolve({
        country: 'FR',
        sources: { movie: 'used', tv: 'used' },
        platforms: [
          {
            key: 'netflix',
            name: 'Netflix',
            provider_ids: [8],
            monetizations: ['flatrate'],
            variants: [
              { provider_id: 8, name: 'Netflix', logo_url: '/api/v1/media/images/netflix' },
            ],
          },
        ],
      });
    return Promise.reject(new Error(`unexpected read ${endpoint}`));
  });
  patch.mockImplementation((_endpoint: string, body: Partial<MediaPreferences>) =>
    Promise.resolve({ ...held, ...body })
  );
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the choices', () => {
  it('draws a platform with its logo, and a lettered tile where the source pictures none', async () => {
    renderSection();
    const netflix = await screen.findByRole('button', { name: 'media.stream.brands.netflix' });
    await waitFor(() =>
      expect(netflix.querySelector('img')?.getAttribute('src')).toContain('/media/images/netflix')
    );
    const arte = screen.getByRole('button', { name: 'media.stream.brands.arte' });
    expect(arte.querySelector('img')).toBeNull();
    expect(arte.querySelector('[aria-hidden="true"]')).toHaveTextContent('m');
  });

  it('credits the section’s sources here, where the Media page no longer does', async () => {
    renderSection();
    const credits = await screen.findByRole('group', { name: 'media.settings.credits_title' });
    expect(within(credits).getByText('media.cinema.attribution')).toBeVisible();
    expect(
      within(credits).getByRole('link', { name: /media\.cinema\.attribution_link/ })
    ).toHaveAttribute('href', 'https://www.themoviedb.org/');
    expect(within(credits).getByRole('link', { name: /media\.stream\.attribution/ })).toHaveAttribute(
      'href',
      'https://www.justwatch.com/'
    );
  });

  it('shows Stream intentions immediately and sends the last typed choice after a delayed save', async () => {
    let finish: (value: MediaPreferences) => void = () => undefined;
    patch.mockImplementationOnce(
      () =>
        new Promise<MediaPreferences>(resolve => {
          finish = resolve;
        })
    );
    const { user } = renderSection();
    const platform = await screen.findByRole('button', { name: 'media.stream.brands.netflix' });
    await user.click(platform);
    expect(platform).toHaveAttribute('aria-pressed', 'true');
    await user.click(platform);
    expect(platform).toHaveAttribute('aria-pressed', 'false');
    await act(async () => finish(preferences({ favorite_stream_platforms: ['netflix'] })));
    await waitFor(() =>
      expect(patches()).toEqual([
        { favorite_stream_platforms: ['netflix'] },
        { favorite_stream_platforms: [] },
      ])
    );
  });
  it('shows the country the language names, the opening views and the favourites by name', async () => {
    renderSection();
    const country = await screen.findByLabelText('media.settings.country');
    expect(country).toHaveValue('language');
    expect(
      within(country).getByRole('option', {
        name: 'media.settings.country_follow_now{"country":"France"}',
      })
    ).toBeInTheDocument();
    expect(screen.getByLabelText('media.settings.tv_view')).toHaveValue('prime');
    expect(screen.getByLabelText('media.settings.cinema_view')).toHaveValue('all');
    expect(await screen.findByText('TF1')).toBeInTheDocument();
  });

  it('sends only the field a change makes, and the follow choice as null', async () => {
    const { user } = renderSection();
    const country = await screen.findByLabelText('media.settings.country');
    await user.selectOptions(country, 'DE');
    await waitFor(() => expect(patches()).toEqual([{ country: 'DE' }]));
    // The list to add from is the new country's, read again.
    await waitFor(() =>
      expect(get).toHaveBeenCalledWith(
        '/media/tv/channels',
        expect.objectContaining({ params: { country: 'DE' } })
      )
    );
    await user.selectOptions(screen.getByLabelText('media.settings.tv_view'), 'live');
    await waitFor(() => expect(patches().at(-1)).toEqual({ tv_view: 'live' }));
    await user.selectOptions(screen.getByLabelText('media.settings.country'), 'language');
    await waitFor(() => expect(patches().at(-1)).toEqual({ country: null }));
  });

  it('adds a channel from the country’s list and removes one, the whole list each time', async () => {
    const { user } = renderSection();
    const add = await screen.findByLabelText('media.settings.favorites_add');
    // A favourite is not offered twice.
    expect(within(add).queryByRole('option', { name: 'TF1' })).toBeNull();
    await user.selectOptions(add, 'M6.fr');
    await waitFor(() => expect(patches()).toEqual([{ favorite_channels: ['TF1.fr', 'M6.fr'] }]));
    await user.click(
      await screen.findByRole('button', {
        name: 'media.tv.channel.favorite_remove{"name":"TF1"}',
      })
    );
    await waitFor(() => expect(patches().at(-1)).toEqual({ favorite_channels: ['M6.fr'] }));
  });

  it('closes the list of channels at the number the API holds, and says it', async () => {
    held = preferences({ favorite_channels: ['TF1.fr'], favorite_channels_max: 1 });
    renderSection();
    expect(await screen.findByLabelText('media.settings.favorites_add')).toBeDisabled();
    expect(screen.getByText('media.tv.channel.favorite_limit{"max":1}')).toBeInTheDocument();
  });
});

describe('the airing alert (lot I)', () => {
  it('turns on alone and at once, its words the bounds the API applies', async () => {
    held = preferences({
      airing_alert_lead_hours: 6,
      airing_alert_start_hour: 9,
      airing_alert_end_hour: 21,
    });
    // The API answers only when the test says so: what shows before is the switch's own.
    let answer = () => undefined as void;
    patch.mockImplementation(
      (_endpoint: string, body: Partial<MediaPreferences>) =>
        new Promise<MediaPreferences>(resolve => {
          answer = () => resolve({ ...held, ...body });
        })
    );
    const { user } = renderSection();
    const alert = await screen.findByRole('switch', { name: 'media.settings.airing_alerts' });
    expect(alert).not.toBeChecked();
    expect(alert).toHaveAccessibleDescription(
      /^media\.settings\.airing_alerts_hint\{"count":6,"start":"9:00","end":"21:00"\}$/
    );

    await user.click(alert);

    const shown = screen.getByRole('switch', { name: 'media.settings.airing_alerts' });
    expect(shown).toBeChecked();
    expect(patches()).toEqual([{ airing_alerts: true }]);
    // While its change is saved, a second toggle is refused and the keyboard stays on it.
    await user.click(shown);
    expect(patches()).toHaveLength(1);
    expect(shown).toBeChecked();
    expect(shown).toHaveFocus();

    await act(async () => answer());
    expect(screen.getByRole('switch', { name: 'media.settings.airing_alerts' })).toBeChecked();
  });

  it('puts the switch back when its save fails, and says so', async () => {
    patch.mockRejectedValue(new Error('refused'));
    const { user } = renderSection();
    const alert = await screen.findByRole('switch', { name: 'media.settings.airing_alerts' });

    await user.click(alert);

    await waitFor(() => expect(toastError).toHaveBeenCalledWith('media.settings.save_failed'));
    expect(screen.getByRole('switch', { name: 'media.settings.airing_alerts' })).not.toBeChecked();
  });
});

describe('when the person is told (lot M)', () => {
  /** The values a list offers, in order. */
  function offered(label: string): string[] {
    const list = screen.getByLabelText(label);
    return within(list)
      .getAllByRole('option')
      .map(option => option.getAttribute('value') ?? '');
  }

  it('offers the leads inside the bounds the API publishes, the one that applies among them', async () => {
    held = preferences({
      airing_alert_lead_hours: 5,
      airing_alert_lead_hours_min: 2,
      airing_alert_lead_hours_max: 24,
    });
    renderSection();
    const lead = await screen.findByLabelText('media.settings.alert_lead');
    // One hour is under the sweep's step and two days over the bound: neither is offered.
    // Five hours is no round choice, but it is what applies: it is said, never replaced.
    expect(offered('media.settings.alert_lead')).toEqual(['2', '3', '5', '6', '12', '24']);
    expect(lead).toHaveValue('5');
  });

  it('sends the lead alone, and the two hours together', async () => {
    // The API keeps what it was sent: each answer carries every change made so far.
    patch.mockImplementation((_endpoint: string, body: Partial<MediaPreferences>) => {
      held = { ...held, ...body };
      return Promise.resolve(held);
    });
    const { user } = renderSection();
    await user.selectOptions(await screen.findByLabelText('media.settings.alert_lead'), '3');
    await waitFor(() => expect(patches()).toEqual([{ airing_alert_lead_hours: 3 }]));

    await user.selectOptions(screen.getByLabelText('media.settings.alert_from'), '10');
    // A window is its two hours: the one left alone leaves with the one changed.
    await waitFor(() =>
      expect(patches().at(-1)).toEqual({ airing_alert_start_hour: 10, airing_alert_end_hour: 22 })
    );
    await user.selectOptions(screen.getByLabelText('media.settings.alert_until'), '0');
    await waitFor(() =>
      expect(patches().at(-1)).toEqual({ airing_alert_start_hour: 10, airing_alert_end_hour: 0 })
    );
    // The hint under the switch says what now applies.
    await waitFor(() =>
      expect(
        screen.getByRole('switch', { name: 'media.settings.airing_alerts' })
      ).toHaveAccessibleDescription(
        'media.settings.airing_alerts_hint{"count":3,"start":"10:00","end":"0:00"}'
      )
    );
  });

  it('never offers a window with no hour in it', async () => {
    held = preferences({ airing_alert_start_hour: 9, airing_alert_end_hour: 21 });
    renderSection();
    const from = await screen.findByLabelText('media.settings.alert_from');
    const until = screen.getByLabelText('media.settings.alert_until');
    expect(within(from).getByRole('option', { name: '21:00' })).toBeDisabled();
    expect(within(until).getByRole('option', { name: '9:00' })).toBeDisabled();
    expect(within(from).getByRole('option', { name: '20:00' })).toBeEnabled();
  });

  it('lets the reminder ring as the broadcast starts or up to the bound the API publishes', async () => {
    held = preferences({ reminder_lead_minutes: 5, reminder_lead_minutes_max: 60 });
    const { user } = renderSection();
    const reminder = await screen.findByLabelText('media.settings.reminder_lead');
    expect(offered('media.settings.reminder_lead')).toEqual(['0', '5', '10', '15', '30', '60']);
    expect(
      within(reminder).getByRole('option', { name: 'media.settings.reminder_at_start' })
    ).toHaveValue('0');
    await user.selectOptions(reminder, '0');
    // Zero is a choice of its own, sent as zero.
    await waitFor(() => expect(patches()).toEqual([{ reminder_lead_minutes: 0 }]));
    expect(screen.getByLabelText('media.settings.reminder_lead')).toHaveValue('0');
  });
});

describe('the preferred genres (lot O)', () => {
  function tvGenres() {
    return within(screen.getByRole('group', { name: 'media.settings.genres_tv' }));
  }
  function cinemaGenres() {
    return within(screen.getByRole('group', { name: 'media.settings.genres_cinema' }));
  }

  it('keeps and drops a TV genre, the whole list each time, and never invites adult content', async () => {
    held = preferences({ favorite_tv_genres: ['movie'] });
    const { user } = renderSection();
    await screen.findByLabelText('media.settings.country');
    const movie = tvGenres().getByRole('button', { name: 'media.tv.genres.movie' });
    expect(movie).toHaveAttribute('aria-pressed', 'true');
    expect(tvGenres().queryByRole('button', { name: 'media.tv.genres.adult' })).toBeNull();

    await user.click(tvGenres().getByRole('button', { name: 'media.tv.genres.documentary' }));
    await waitFor(() =>
      expect(patches()).toEqual([{ favorite_tv_genres: ['movie', 'documentary'] }])
    );
    await user.click(tvGenres().getByRole('button', { name: 'media.tv.genres.movie' }));
    await waitFor(() => expect(patches().at(-1)).toEqual({ favorite_tv_genres: ['documentary'] }));
    // The chip pressed keeps the keyboard: a save never takes it.
    expect(tvGenres().getByRole('button', { name: 'media.tv.genres.movie' })).toHaveFocus();
  });

  it('names the cinema genres as TMDB does and sends their ids', async () => {
    held = preferences({ favorite_cinema_genres: [18] });
    const { user } = renderSection();
    const drama = await within(
      await screen.findByRole('group', { name: 'media.settings.genres_cinema' })
    ).findByRole('button', { name: 'Drame' });
    expect(drama).toHaveAttribute('aria-pressed', 'true');
    await user.click(cinemaGenres().getByRole('button', { name: 'Horreur' }));
    await waitFor(() => expect(patches()).toEqual([{ favorite_cinema_genres: [18, 27] }]));
  });

  it('lets a full list of cinema genres only let go', async () => {
    held = preferences({ favorite_cinema_genres: [18], favorite_cinema_genres_max: 1 });
    const { user } = renderSection();
    await within(
      await screen.findByRole('group', { name: 'media.settings.genres_cinema' })
    ).findByRole('button', { name: 'Drame' });
    expect(cinemaGenres().getByRole('button', { name: 'Comédie' })).toBeDisabled();
    await user.click(cinemaGenres().getByRole('button', { name: 'Drame' }));
    await waitFor(() => expect(patches()).toEqual([{ favorite_cinema_genres: [] }]));
  });

  it('says a failed read of the cinema genres, reads again and hands the keyboard to them', async () => {
    let tries = 0;
    genresRead = () => {
      tries += 1;
      return tries === 1 ? Promise.reject(new Error('down')) : Promise.resolve(GENRES);
    };
    const { user } = renderSection();
    expect(await screen.findByText('media.settings.genres_unavailable')).toBeInTheDocument();
    // The TV genres do not depend on that read.
    expect(tvGenres().getByRole('button', { name: 'media.tv.genres.movie' })).toBeEnabled();
    await user.click(cinemaGenres().getByRole('button', { name: 'media.tv.states.retry' }));
    const first = await within(
      await screen.findByRole('group', { name: 'media.settings.genres_cinema' })
    ).findByRole('button', { name: 'Drame' });
    // The Retry left with the failure: the keyboard it held lands on what it read.
    await waitFor(() => expect(first).toHaveFocus());
    expect(tries).toBe(2);
  });

  it('says an instance with no cinema set up, with no Retry that could never succeed', async () => {
    genresRead = () =>
      Promise.reject(
        new ApiError('not set up', 503, {
          detail: { code: 'service_not_set_up', service: 'tmdb', reason: 'no_key' },
        })
      );
    renderSection();
    expect(await screen.findByText('media.cinema.states.unavailable')).toBeInTheDocument();
    expect(screen.queryByText('media.settings.genres_unavailable')).toBeNull();
    expect(screen.queryByRole('button', { name: 'media.tv.states.retry' })).toBeNull();
    // The TV genres do not depend on TMDB.
    expect(tvGenres().getByRole('button', { name: 'media.tv.genres.movie' })).toBeEnabled();
  });
});

describe('what the section says', () => {
  it('keeps the record readable under the operator’s switch, its changes closed', async () => {
    appConfig.open = false;
    held = preferences({ airing_alerts: true, favorite_channels: ['TF1.fr'] });
    renderSection();
    expect(await screen.findByText('media.settings.switched_off')).toBeInTheDocument();
    expect(screen.getByLabelText('media.settings.country')).toBeDisabled();
    expect(screen.getByLabelText('media.settings.tv_view')).toBeDisabled();
    // The alert the person turned on stays said, its change closed.
    const alert = screen.getByRole('switch', { name: 'media.settings.airing_alerts' });
    expect(alert).toBeChecked();
    expect(alert).toBeDisabled();
    // The section's own reads are closed with it: nothing is asked that could only be
    // refused, so no failure and no Retry that could never work. A favourite keeps its id.
    expect(screen.getByText('TF1.fr')).toBeInTheDocument();
    expect(screen.queryByLabelText('media.settings.favorites_add')).toBeNull();
    expect(screen.queryByRole('button', { name: 'media.tv.states.retry' })).toBeNull();
    expect(asked()).toEqual(['/media/preferences']);
  });

  it('closes every precise setting with the switch, and says how many cinema genres are kept', async () => {
    appConfig.open = false;
    held = preferences({ favorite_tv_genres: ['movie'], favorite_cinema_genres: [18, 35] });
    renderSection();
    await screen.findByText('media.settings.switched_off');
    for (const label of [
      'media.settings.alert_lead',
      'media.settings.alert_from',
      'media.settings.alert_until',
      'media.settings.reminder_lead',
    ]) {
      expect(screen.getByLabelText(label)).toBeDisabled();
    }
    const tv = screen.getByRole('group', { name: 'media.settings.genres_tv' });
    const kept = within(tv).getByRole('button', { name: 'media.tv.genres.movie' });
    expect(kept).toHaveAttribute('aria-pressed', 'true');
    expect(kept).toBeDisabled();
    // The cinema's names are the section's read, closed: the record says the number kept.
    const cinema = screen.getByRole('group', { name: 'media.settings.genres_cinema' });
    expect(within(cinema).getByText('media.settings.genres_kept{"count":2}')).toBeInTheDocument();
    expect(within(cinema).queryAllByRole('button')).toHaveLength(0);
  });

  it('puts the server’s choice back when a save fails, and says so', async () => {
    patch.mockRejectedValue(new Error('refused'));
    const { user } = renderSection();
    const view = await screen.findByLabelText('media.settings.tv_view');
    await user.selectOptions(view, 'live');
    await waitFor(() => expect(toastError).toHaveBeenCalledWith('media.settings.save_failed'));
    expect(screen.getByLabelText('media.settings.tv_view')).toHaveValue('prime');
  });

  it('says a read that failed and reads again on demand', async () => {
    let reads = 0;
    preferencesRead = () => {
      reads += 1;
      return reads === 1 ? Promise.reject(new Error('down')) : Promise.resolve(held);
    };
    const { user } = renderSection();
    await user.click(await screen.findByRole('button', { name: 'media.tv.states.retry' }));
    const country = await screen.findByLabelText('media.settings.country');
    // The Retry left with the failure: the keyboard it held lands on the section's first field.
    await waitFor(() => expect(country).toHaveFocus());
  });

  it('reads the channels again on demand, then hands the keyboard to their list', async () => {
    let reads = 0;
    get.mockImplementation((endpoint: string) => {
      if (endpoint === '/media/preferences') return preferencesRead();
      if (endpoint === '/media/cinema/genres') return genresRead();
      if (endpoint !== '/media/tv/channels') return Promise.reject(new Error(endpoint));
      reads += 1;
      return reads === 1 ? Promise.reject(new Error('down')) : Promise.resolve(channels);
    });
    const { user } = renderSection();
    await screen.findByText('media.settings.channels_failed');
    await user.click(screen.getByRole('button', { name: 'media.tv.states.retry' }));
    const list = await screen.findByLabelText('media.settings.favorites_add');
    // The Retry left with the failure: the keyboard it held lands on the list it read.
    await waitFor(() => expect(list).toHaveFocus());
    expect(reads).toBe(2);
  });

  it('says why no channel can be added while the list is being prepared', async () => {
    channels = { ...channelList(), state: 'preparing', channels: [] };
    renderSection();
    expect(await screen.findByText('media.settings.channels_preparing')).toBeInTheDocument();
    // The favourite of a list not read yet keeps its source id.
    expect(screen.getByText('TF1.fr')).toBeInTheDocument();
  });
});
