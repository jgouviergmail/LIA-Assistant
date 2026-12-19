/**
 * The weather page: the person's place read in full, through the real hook and
 * query layer (only the HTTP client is replaced), and honest about what it
 * could not read. The global i18n stub echoes keys.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type { OfficialAlertItem } from '@/types/briefing';
import type { WeatherPageData, WeatherPageResponse } from '@/types/weather-page';

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { ...original.default, get } };
});

// The app configuration is an input of the page (whether the deployment mounts
// weather alerts), not the reading under test: it is given, so every count of
// the page's own reads below stays exact.
const appConfig = vi.hoisted(() => ({ weatherAlertsMounted: false }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'u-1' } }) }));
const { geolocation } = vi.hoisted(() => ({
  geolocation: {
    current: {
      isEnabled: false,
      coordinates: null,
      error: null,
      permission: 'prompt',
      initialized: true,
    } as {
      isEnabled: boolean;
      coordinates: { lat: number; lon: number } | null;
      error: string | null;
      permission: 'granted' | 'denied' | 'prompt' | 'unsupported';
      initialized: boolean;
    },
  },
}));
vi.mock('@/hooks/useGeolocation', () => ({ useGeolocation: () => geolocation.current }));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: { features: { weather_alerts_enabled: appConfig.weatherAlertsMounted } },
    loading: false,
    error: null,
  }),
}));

import { publishApplicationResources } from '@/lib/application-resources';
import { ERROR_CODE_LOCATION_NOT_CONFIGURED } from '@/types/briefing';

import { WeatherPage } from '../WeatherPage';

function alert(overrides: Partial<OfficialAlertItem> = {}): OfficialAlertItem {
  return {
    title: 'Vigilance modérée vent',
    severity: 'MODERATE',
    event_type: 'WIND',
    starts_at: '2026-11-20T05:00:00Z',
    ends_at: '2026-11-20T23:00:00Z',
    starts_local: '06:00',
    starts_date_iso: '2026-11-20',
    ends_local: '00:00',
    ends_date_iso: '2026-11-21',
    in_force: true,
    source_name: 'Météo-France',
    source_url: 'http://www.meteofrance.com/accueil',
    ...overrides,
  };
}

function reading(overrides: Partial<WeatherPageData> = {}): WeatherPageData {
  return {
    place: { name: 'Annecy', source: 'last_known' },
    today_iso: '2026-11-20',
    now: {
      temperature_c: 9.9,
      feels_like_c: 7.2,
      condition_code: 'Clouds',
      description: 'très nuageux',
      is_day: true,
      humidity_percent: 78,
      dew_point_c: 6.1,
      pressure_hpa: 1004,
      visibility_km: 16,
      uv_index: 0,
      cloud_cover_percent: 88,
      wind_kmh: 23,
      gust_kmh: 41,
      wind_degrees: 225,
      wind_cardinal: 'SW',
      precipitation_percent: 14,
      rain_last_hour_mm: 0,
      thunderstorm_percent: 4,
      wind_chill_c: 7,
      heat_index_c: null,
      change_24h_c: 0.8,
      precipitation_24h_mm: 3,
    },
    today: {
      temp_min_c: 6.4,
      temp_max_c: 12.6,
      sunrise_local: '08:06',
      sunset_local: '17:04',
      moon_phase: 'waxing_gibbous',
    },
    hours: Array.from({ length: 24 }, (_, index) => ({
      starts_at: new Date(Date.UTC(2026, 10, 20, 18 + index)).toISOString(),
      time_local: `${String((19 + index) % 24).padStart(2, '0')}:00`,
      temperature_c: 11 - index * 0.2,
      feels_like_c: 9,
      condition_code: 'Clouds',
      description: 'couvert',
      is_day: index < 2,
      precipitation_percent: index === 5 ? 60 : 10,
      wind_kmh: 18,
    })),
    days: Array.from({ length: 10 }, (_, index) => ({
      date_iso: `2026-11-${String(20 + index).padStart(2, '0')}`,
      temp_min_c: 4 + (index % 3),
      temp_max_c: 9 + (index % 4),
      condition_code: index === 2 ? 'Rain' : 'Clouds',
      description: index === 2 ? 'averses de pluie' : 'couvert',
      precipitation_percent: index === 2 ? 60 : 15,
      thunderstorm_percent: 0,
      sunrise_local: '08:06',
      sunset_local: '17:04',
    })),
    official_alerts: { state: 'used', alerts: [alert()], truncated: false },
    ...overrides,
  };
}

function answer(overrides: Partial<WeatherPageResponse> = {}): WeatherPageResponse {
  return {
    status: 'ok',
    error_code: null,
    generated_at: '2026-11-20T18:00:00Z',
    data: reading(),
    cost: null,
    ...overrides,
  };
}

beforeEach(() => {
  get.mockReset();
  appConfig.weatherAlertsMounted = false;
  geolocation.current = {
    isEnabled: false,
    coordinates: null,
    error: null,
    permission: 'prompt',
    initialized: true,
  };
});

/** The deployment's weather alerts, and the reading. */
function serve(weatherAlertsMounted: boolean) {
  appConfig.weatherAlertsMounted = weatherAlertsMounted;
  get.mockResolvedValue(answer());
}

describe("the way to the person's own alerts", () => {
  it('ends the official alerts panel on the alerts settings where the deployment mounts them', async () => {
    serve(true);
    renderWithProviders(<WeatherPage lng="fr" />);

    const panel = await screen.findByRole('region', { name: 'weather_page.alerts_title' });
    expect(
      await within(panel).findByRole('link', { name: 'weather_page.alerts_configure' })
    ).toHaveAttribute('href', '/fr/dashboard/settings?section=weather-alerts');
  });

  it('offers no such way where the deployment mounts no weather alerts', async () => {
    serve(false);
    renderWithProviders(<WeatherPage lng="fr" />);

    const panel = await screen.findByRole('region', { name: 'weather_page.alerts_title' });
    expect(within(panel).queryByRole('link', { name: 'weather_page.alerts_configure' })).toBeNull();
  });
});

describe('a reading', () => {
  it('opens on the place, the conditions and the temperature', async () => {
    get.mockResolvedValue(answer());
    renderWithProviders(<WeatherPage lng="fr" />);

    expect(await screen.findByRole('heading', { level: 2, name: 'Annecy' })).toBeVisible();
    expect(screen.getByRole('heading', { level: 1, name: 'weather_page.title' })).toBeVisible();
    expect(screen.getByText('10°C')).toBeVisible();
    expect(screen.getByText('très nuageux')).toBeVisible();
    expect(screen.getByText('weather_page.source.last_known')).toBeVisible();
    expect(get).toHaveBeenCalledWith('/briefing/weather', expect.anything());
  });

  it("states today's four facts as named tiles beside the figure", async () => {
    get.mockResolvedValue(answer());
    renderWithProviders(<WeatherPage lng="fr" />);

    const hero = await screen.findByRole('region', { name: 'Annecy' });
    const facts = Object.fromEntries(
      within(hero)
        .getAllByRole('term')
        .map(term => [term.textContent, term.nextElementSibling?.textContent])
    );
    expect(facts).toEqual({
      'weather_page.range_label': '6° / 13°',
      'weather_page.rain_label': '14%',
      'weather_page.sunrise': '08:06',
      'weather_page.sunset': '17:04',
    });
  });

  it('leaves out a fact the provider did not give, never a lone dash', async () => {
    const data = reading();
    get.mockResolvedValue(
      answer({
        data: {
          ...data,
          now: { ...data.now, precipitation_percent: null },
          today: { ...data.today, temp_max_c: null, sunrise_local: null, sunset_local: null },
        },
      })
    );
    renderWithProviders(<WeatherPage lng="fr" />);

    const hero = await screen.findByRole('region', { name: 'Annecy' });
    const terms = within(hero)
      .getAllByRole('term')
      .map(term => term.textContent);
    // One known bound keeps its place; an unknown chance of rain is not stated.
    expect(terms).toEqual(['weather_page.range_label']);
    expect(within(hero).getByText('6° / —')).toBeVisible();
  });

  it('lays out the four measures of the hour', async () => {
    get.mockResolvedValue(answer());
    renderWithProviders(<WeatherPage lng="fr" />);

    const metrics = await screen.findByRole('region', { name: 'weather_page.metrics' });
    for (const title of [
      'weather_page.wind_title',
      'weather_page.humidity_title',
      'weather_page.uv_title',
      'weather_page.pressure_title',
    ]) {
      expect(within(metrics).getByRole('heading', { level: 3, name: title })).toBeVisible();
    }
    expect(within(metrics).getByText('23 km/h')).toBeVisible();
    expect(within(metrics).getByText('1004 hPa')).toBeVisible();
    expect(within(metrics).getByText('weather_page.uv.low')).toBeVisible();
  });

  it('chooses an hour with a native button and the readout follows', async () => {
    get.mockResolvedValue(answer());
    const { user } = renderWithProviders(<WeatherPage lng="fr" />);

    const hours = await screen.findByRole('group', { name: 'weather_page.hour_choice' });
    const buttons = within(hours).getAllByRole('button');
    expect(buttons).toHaveLength(24);
    expect(buttons[0]).toHaveAttribute('aria-pressed', 'true');

    await user.click(within(hours).getByRole('button', { name: /^21:00/ }));

    expect(within(hours).getByRole('button', { name: /^21:00/ })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(buttons[0]).toHaveAttribute('aria-pressed', 'false');
    const section = screen.getByRole('region', { name: 'weather_page.hourly_title' });
    expect(within(section).getAllByText('21:00').length).toBeGreaterThanOrEqual(2);
  });

  it('lets a keyboard reach the plot that scrolls on a narrow screen', async () => {
    get.mockResolvedValue(answer());
    const { user } = renderWithProviders(<WeatherPage lng="fr" />);

    const section = await screen.findByRole('region', { name: 'weather_page.hourly_title' });
    const plot = within(section).getByRole('region', { name: 'weather_page.hourly_chart_label' });
    expect(
      within(plot).getByRole('img', { name: 'weather_page.hourly_chart_label' })
    ).toBeVisible();
    plot.focus();
    expect(plot).toHaveFocus();
    await user.tab();
    // Next in the tab order: the first hour of the strip.
    expect(within(section).getAllByRole('button')[0]).toHaveFocus();
  });

  it('draws the curve at its own width: hours spread out, labels keep their size', async () => {
    // The page's curve measures its box: one drawing unit is one pixel.
    class WideObserver {
      constructor(private readonly callback: ResizeObserverCallback) {}
      observe(target: Element): void {
        const width = 1300;
        const contentRect = {
          x: 0,
          y: 0,
          top: 0,
          left: 0,
          width,
          height: 170,
          right: width,
          bottom: 170,
          toJSON: () => ({}),
        };
        this.callback(
          [
            {
              target,
              contentRect,
              borderBoxSize: [],
              contentBoxSize: [],
              devicePixelContentBoxSize: [],
            },
          ],
          this
        );
      }
      unobserve(): void {}
      disconnect(): void {}
    }
    get.mockResolvedValue(answer());

    // Every hour retains a temperature and rain value, including when scrolling.
    const narrow = renderWithProviders(<WeatherPage lng="fr" />);
    const narrowPlot = await screen.findByRole('img', { name: 'weather_page.hourly_chart_label' });
    expect(narrowPlot).toHaveAttribute('viewBox', '0 0 1056 164');
    expect(narrowPlot.querySelectorAll('text')).toHaveLength(48);
    narrow.unmount();

    vi.stubGlobal('ResizeObserver', WideObserver);
    try {
      renderWithProviders(<WeatherPage lng="fr" />);
      const wide = await screen.findByRole('img', { name: 'weather_page.hourly_chart_label' });
      await waitFor(() => expect(wide).toHaveAttribute('viewBox', '0 0 1300 164'));
      // Each hour keeps its temperature and precipitation label.
      expect(wide.querySelectorAll('text')).toHaveLength(48);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('lists every provider day, today named, with its range', async () => {
    get.mockResolvedValue(answer());
    renderWithProviders(<WeatherPage lng="fr" />);

    const days = await screen.findByRole('region', { name: 'weather_page.days_title' });
    const rows = within(days).getAllByRole('listitem');
    expect(rows).toHaveLength(10);
    expect(within(rows[0]).getByText('weather_page.today')).toBeVisible();
    expect(within(rows[1]).getByText('weather_page.tomorrow')).toBeVisible();
    expect(within(rows[2]).getByText('averses de pluie')).toBeVisible();
    expect(within(rows[2]).getByText('60%')).toBeVisible();
  });

  it('states the official alerts with their level and their source link', async () => {
    get.mockResolvedValue(answer());
    renderWithProviders(<WeatherPage lng="fr" />);

    const panel = await screen.findByRole('region', { name: 'weather_page.alerts_title' });
    const [item] = within(panel).getAllByRole('listitem');
    expect(item).toHaveAttribute('data-severity', 'MODERATE');
    expect(within(item).getByText('Vigilance modérée vent')).toBeVisible();
    expect(within(item).getByRole('link')).toHaveAttribute(
      'href',
      'http://www.meteofrance.com/accueil'
    );
    // The hero's chip leads to the panel.
    expect(screen.getByRole('link', { name: 'weather_page.alerts_count' })).toHaveAttribute(
      'href',
      '#weather-alerts'
    );
  });

  it.each(['empty', 'not_covered', 'unavailable'] as const)(
    'says what kind of nothing the alerts are: %s',
    async state => {
      get.mockResolvedValue(
        answer({ data: reading({ official_alerts: { state, alerts: [], truncated: false } }) })
      );
      renderWithProviders(<WeatherPage lng="fr" />);

      const panel = await screen.findByRole('region', { name: 'weather_page.alerts_title' });
      expect(within(panel).getByText(`weather_page.alerts_state.${state}`)).toBeVisible();
      expect(screen.queryByRole('link', { name: 'weather_page.alerts_count' })).toBeNull();
    }
  );

  it('reads the ephemerides and the last 24 hours', async () => {
    get.mockResolvedValue(answer());
    renderWithProviders(<WeatherPage lng="fr" />);

    const panel = await screen.findByRole('region', { name: 'weather_page.ephemeris_title' });
    expect(within(panel).getByText('weather_page.moon.waxing_gibbous')).toBeVisible();
    expect(within(panel).getByText('08:06')).toBeVisible();
    expect(within(panel).getByText('4%')).toBeVisible();
  });

  it('states a missing measure as a dash, never a zero', async () => {
    const data = reading();
    get.mockResolvedValue(
      answer({ data: { ...data, now: { ...data.now, pressure_hpa: null, wind_kmh: null } } })
    );
    renderWithProviders(<WeatherPage lng="fr" />);

    const metrics = await screen.findByRole('region', { name: 'weather_page.metrics' });
    expect(within(metrics).getAllByText('—').length).toBeGreaterThanOrEqual(2);
    expect(within(metrics).queryByText('0 hPa')).toBeNull();
  });
});

describe('no reading', () => {
  it('sends a person with no place to the location settings', async () => {
    get.mockResolvedValue(
      answer({ status: 'not_configured', error_code: 'location_not_configured', data: null })
    );
    renderWithProviders(<WeatherPage lng="fr" />);

    expect(await screen.findByText('weather_page.no_place_title')).toBeVisible();
    expect(screen.getByRole('link', { name: 'weather_page.open_settings' })).toHaveAttribute(
      'href',
      '/fr/dashboard/settings?section=location'
    );
  });

  it('offers a retry when the provider failed, and reads again', async () => {
    get.mockResolvedValueOnce(answer({ status: 'error', error_code: 'rate_limited', data: null }));
    get.mockResolvedValueOnce(answer());
    const { user } = renderWithProviders(<WeatherPage lng="fr" />);

    await user.click(await screen.findByRole('button', { name: 'weather_page.retry' }));

    expect(await screen.findByRole('heading', { level: 2, name: 'Annecy' })).toBeVisible();
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('reads once while its retry is on its way, then hands the keyboard on', async () => {
    get.mockResolvedValueOnce(answer({ status: 'error', error_code: 'rate_limited', data: null }));
    let release: (value: WeatherPageResponse) => void = () => {};
    get.mockReturnValueOnce(new Promise(resolve => (release = resolve)));
    const { user } = renderWithProviders(<WeatherPage lng="fr" />);
    const retry = await screen.findByRole('button', { name: 'weather_page.retry' });
    await user.click(retry);

    // Busy, never disabled: the pressed Retry keeps the keyboard and refuses a second read.
    expect(retry).toHaveFocus();
    expect(retry).toHaveAttribute('aria-busy', 'true');
    await user.click(retry);
    expect(get).toHaveBeenCalledTimes(2);

    await act(async () => release(answer()));
    expect(await screen.findByRole('heading', { level: 2, name: 'Annecy' })).toBeVisible();
    expect(document.body).not.toHaveFocus();
  });

  it('keeps the reading on screen while a refresh is under way', async () => {
    get.mockResolvedValueOnce(answer());
    let release: (value: WeatherPageResponse) => void = () => {};
    get.mockReturnValueOnce(new Promise(resolve => (release = resolve)));
    const { user } = renderWithProviders(<WeatherPage lng="fr" />);

    await screen.findByRole('heading', { level: 2, name: 'Annecy' });
    await user.click(screen.getByRole('button', { name: /weather_page.refresh/ }));

    expect(screen.getByRole('heading', { level: 2, name: 'Annecy' })).toBeVisible();
    release(answer());
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
  });
});

describe('what a reading cost', () => {
  it('closes the page with its price, in the chat meter’s own line', async () => {
    get.mockResolvedValue(
      answer({
        cost: {
          tokens_in: 0,
          tokens_out: 0,
          tokens_cache: 0,
          google_requests: 2,
          cost_eur: 0.00855,
        },
      })
    );
    renderWithProviders(<WeatherPage lng="fr" />);

    expect(await screen.findByText(/2 GOOGLE/)).toBeInTheDocument();
    expect(screen.getByText(/0,008550/)).toBeInTheDocument();
  });
});

describe('a page that found no place', () => {
  const noPlace = () =>
    answer({
      status: 'not_configured',
      error_code: ERROR_CODE_LOCATION_NOT_CONFIGURED,
      data: null,
      cost: null,
    });

  it('reads again once the browser’s position reaches the server', async () => {
    // Back after the position's freshness lapsed: the page reads before the position is sent.
    get.mockResolvedValueOnce(noPlace()).mockResolvedValueOnce(answer());
    renderWithProviders(<WeatherPage lng="fr" />);
    expect(await screen.findByText('weather_page.no_place_title')).toBeInTheDocument();

    act(() => publishApplicationResources('u-1', new Set(['locations'])));

    expect(await screen.findByRole('heading', { level: 2, name: 'Annecy' })).toBeVisible();
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('is not read again for a position sent while it shows a reading', async () => {
    get.mockResolvedValue(answer());
    renderWithProviders(<WeatherPage lng="fr" />);
    await screen.findByRole('heading', { level: 2, name: 'Annecy' });

    act(() => publishApplicationResources('u-1', new Set(['locations'])));

    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
  });
});

describe('where the browser is', () => {
  it('reads there when the geolocation is on, rounded to the place, never to the doorstep', async () => {
    // With no home and nothing remembered, the page still reads where the person is
    // (owner, 2026-12-14): the position goes with this read alone, rounded to two decimals.
    geolocation.current = {
      isEnabled: true,
      coordinates: { lat: 45.899123, lon: 6.129876 },
      error: null,
      permission: 'granted',
      initialized: true,
    };
    get.mockResolvedValue(answer());
    renderWithProviders(<WeatherPage lng="fr" />);

    await screen.findByRole('heading', { level: 2, name: 'Annecy' });
    expect(get.mock.calls[0][0]).toBe('/briefing/weather');
    expect(get.mock.calls[0][1]?.params).toEqual({ lat: 45.9, lon: 6.13 });
  });

  it('sends no position while the geolocation is off', async () => {
    get.mockResolvedValue(answer());
    renderWithProviders(<WeatherPage lng="fr" />);

    await screen.findByRole('heading', { level: 2, name: 'Annecy' });
    expect(get.mock.calls[0][1]?.params).toBeUndefined();
  });

  it('names a place read there as the current position', async () => {
    const live = reading();
    get.mockResolvedValue(answer({ data: { ...live, place: { ...live.place, source: 'live' } } }));
    renderWithProviders(<WeatherPage lng="fr" />);

    expect(await screen.findByText('weather_page.source.live')).toBeVisible();
  });
});
