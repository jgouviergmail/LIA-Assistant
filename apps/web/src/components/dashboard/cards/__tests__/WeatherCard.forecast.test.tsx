/**
 * The weather card's 2026-11-20 additions, driven only by received weather:
 * the authorities' alerts (their words, their level in words, never « none »
 * for « could not look »), the next 24 hours, the sun, the feels-like and the
 * strip's chances of rain.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type {
  CardSection,
  DailyForecastItem,
  HourlyForecastPoint,
  OfficialAlertItem,
  OfficialAlertsData,
  WeatherData,
} from '@/types/briefing';

const { language } = vi.hoisted(() => ({ language: { current: 'fr' } }));
/** Keys stay visible, interpolations ride along: what the card asked for is readable. */
function translate(key: string, options?: Record<string, unknown>) {
  const short = key.replace('dashboard.briefing.cards.weather.', '');
  if (short === 'temp') return `${String(options?.value)}°C`;
  if (key.includes('.wind_cardinal.')) return String(options?.defaultValue ?? '');
  const values = options ? Object.values(options).map(String).join('|') : '';
  return values ? `${short}(${values})` : short;
}
vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: translate, i18n: { language: language.current } }),
}));

import { WeatherCard, WeatherContent } from '../WeatherCard';

function day(overrides: Partial<DailyForecastItem> = {}): DailyForecastItem {
  return {
    date_iso: '2026-11-20',
    temp_min_c: 4,
    temp_max_c: 12,
    condition_code: 'Rain',
    icon_emoji: '🌧️',
    precipitation_percent: 70,
    thunderstorm_percent: 10,
    ...overrides,
  };
}

function hours(count: number): HourlyForecastPoint[] {
  return Array.from({ length: count }, (_, index) => ({
    starts_at: new Date(Date.UTC(2026, 10, 20, 18 + index)).toISOString(),
    time_local: `${String((19 + index) % 24).padStart(2, '0')}:00`,
    temperature_c: 10 - index * 0.25,
    precipitation_percent: index === 5 ? 60 : 10,
    condition_code: index === 5 ? 'Rain' : 'Clouds',
  }));
}

function alert(overrides: Partial<OfficialAlertItem> = {}): OfficialAlertItem {
  return {
    title: 'Vigilance orange vent',
    severity: 'SEVERE',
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

function alerts(overrides: Partial<OfficialAlertsData> = {}): OfficialAlertsData {
  return { state: 'used', alerts: [alert()], truncated: false, ...overrides };
}

function section(overrides: Partial<WeatherData> = {}): CardSection<WeatherData> {
  return {
    status: 'ok',
    generated_at: '2026-11-20T18:00:00Z',
    error_code: null,
    error_message: null,
    from_cache: false,
    stale_generated_at: null,
    last_attempt_at: null,
    data: {
      temperature_c: 9.9,
      temperature_min_c: 6.7,
      temperature_max_c: 12.6,
      condition_code: 'Clouds',
      description: 'Nuageux',
      icon_emoji: '☁️',
      location_city: 'Paris',
      wind_speed_kmh: 13,
      wind_direction_cardinal: null,
      precipitation_probability: 0.1,
      forecast_alert: null,
      daily_forecast: [day(), day({ date_iso: '2026-11-21', temp_min_c: 6, temp_max_c: 10 })],
      air_quality: null,
      pollen: [],
      feels_like_c: 7.2,
      sunrise_local: '08:07',
      sunset_local: '17:04',
      hourly_forecast: hours(24),
      official_alerts: alerts(),
      today_iso: '2026-11-20',
      ...overrides,
    },
  };
}

function show(overrides: Partial<WeatherData> = {}) {
  return renderWithProviders(
    <WeatherCard section={section(overrides)} isRefreshing={false} onRefresh={vi.fn()} />
  );
}

beforeEach(() => {
  language.current = 'fr';
});

describe('the door to the weather page', () => {
  it('makes the whole reading one link to the page, named for it, with no visible door', () => {
    show();
    const door = screen.getByRole('link', { name: /open_page/ });
    expect(door).toHaveAttribute('href', '/fr/dashboard/weather');
    // The reading is inside the link: a click on the figure or the days opens the page.
    expect(within(door).getByText('10°C')).toBeVisible();
    expect(within(door).getByText('Paris')).toBeVisible();
    // The door's words are its name, never a line on the card (owner request 2026-11-21).
    expect(screen.queryByText(/open_page/)).toBeNull();
  });

  it('never nests the authorities’ links inside it', () => {
    show();
    const door = screen.getByRole('link', { name: /open_page/ });
    const source = screen.getByRole('link', { name: 'official_alert_source(Météo-France)' });
    expect(door.contains(source)).toBe(false);
    expect(door.querySelector('a, button, [tabindex]')).toBeNull();
  });

  it('follows the reader’s language', () => {
    language.current = 'de';
    show();
    expect(screen.getByRole('link', { name: /open_page/ })).toHaveAttribute(
      'href',
      '/de/dashboard/weather'
    );
  });

  it('is the reading alone where no page is offered (the world’s panel)', () => {
    renderWithProviders(<WeatherContent data={section().data!} />);
    expect(screen.queryByRole('link', { name: /open_page/ })).toBeNull();
    expect(screen.getByText('10°C')).toBeVisible();
  });
});

describe('the official alerts', () => {
  it('states the level in words, the authority title, the end and the source', () => {
    show();
    const list = screen.getByRole('list', { name: 'official_alerts' });
    const [row] = within(list).getAllByRole('listitem');
    expect(row).toHaveAttribute('data-severity', 'SEVERE');
    expect(within(row).getByText('official_alert_severity.SEVERE')).toBeVisible();
    expect(within(row).getByText('Vigilance orange vent')).toBeVisible();
    // Ends tomorrow at midnight: the weekday rides with the time.
    expect(within(row).getByText(/official_alert_until\(sam\. 00:00\)/)).toBeVisible();
    const source = within(row).getByRole('link', {
      name: 'official_alert_source(Météo-France)',
    });
    expect(source).toHaveAttribute('href', 'http://www.meteofrance.com/accueil');
    expect(source).toHaveAttribute('target', '_blank');
    expect(source).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('announces an alert that has not started from its start, today without a weekday', () => {
    show({
      official_alerts: alerts({
        alerts: [
          alert({ in_force: false, starts_local: '18:00', ends_local: null, ends_date_iso: null }),
        ],
      }),
    });
    expect(screen.getByText(/official_alert_from\(18:00\)/)).toBeVisible();
  });

  it('says it could not look, never that there is no alert', () => {
    show({ official_alerts: { state: 'unavailable', alerts: [], truncated: false } });
    expect(screen.getByTestId('weather-official-alerts-unavailable')).toHaveTextContent(
      'official_alerts_unavailable'
    );
    expect(screen.queryByRole('list', { name: 'official_alerts' })).toBeNull();
  });

  it.each(['empty', 'not_covered'] as const)('shows nothing for %s', state => {
    show({ official_alerts: { state, alerts: [], truncated: false } });
    expect(screen.queryByTestId('weather-official-alerts')).toBeNull();
    expect(screen.queryByTestId('weather-official-alerts-unavailable')).toBeNull();
  });

  it('links a source only when it is a web address', () => {
    show({ official_alerts: alerts({ alerts: [alert({ source_url: 'javascript:alert(1)' })] }) });
    expect(screen.queryByRole('link', { name: /official_alert_source/ })).toBeNull();
    expect(screen.getByText(/official_alert_source\(Météo-France\)/)).toBeVisible();
  });

  it('states a page the provider cut', () => {
    show({ official_alerts: alerts({ truncated: true }) });
    expect(screen.getByText('official_alerts_truncated')).toBeVisible();
  });
});

describe('the next 24 hours', () => {
  it('draws one labelled chart and an hour-by-hour table for assistive technologies', () => {
    show();
    const chart = screen.getByTestId('weather-hourly-chart');
    expect(within(chart).getByRole('img')).toHaveAccessibleName('hourly_summary(4|10|60)');
    const table = within(chart).getByRole('table', { name: 'hourly_table_caption' });
    expect(within(table).getAllByRole('row')).toHaveLength(25);
    expect(within(table).getByRole('rowheader', { name: '19:00' })).toBeInTheDocument();
    // The rainiest hour is labelled on the plot, once.
    expect(within(chart).getAllByText('60%').length).toBeGreaterThanOrEqual(1);
  });

  it('draws no chart for a card cached before the hours existed', () => {
    show({ hourly_forecast: undefined });
    expect(screen.queryByTestId('weather-hourly-chart')).toBeNull();
  });
});

describe('the sun and the feels-like', () => {
  it('states sunrise, sunset and the feels-like temperature', () => {
    show();
    expect(screen.getByText('08:07')).toBeVisible();
    expect(screen.getByText('17:04')).toBeVisible();
    expect(screen.getByText('sunrise')).toHaveClass('sr-only');
    expect(screen.getByText('feels_like(7)')).toBeVisible();
  });

  it('omits what a cached card does not carry', () => {
    show({ sunrise_local: undefined, sunset_local: undefined, feels_like_c: undefined });
    expect(screen.queryByText('sunrise')).toBeNull();
    expect(screen.queryByText(/feels_like/)).toBeNull();
  });
});

describe('the daily strip', () => {
  it('states each day’s chance of rain, in words for assistive technologies', () => {
    show();
    const strip = screen.getAllByRole('list').find(list => list.querySelector('time'));
    expect(strip).toBeDefined();
    const [first] = within(strip as HTMLElement).getAllByRole('listitem');
    expect(within(first).getByText('70%')).toBeVisible();
    expect(within(first).getByText('day_rain(70)')).toHaveClass('sr-only');
  });

  it('never shows the raw condition code as a tooltip', () => {
    show();
    const strip = screen.getAllByRole('list').find(list => list.querySelector('time'));
    for (const item of within(strip as HTMLElement).getAllByRole('listitem')) {
      expect(item).not.toHaveAttribute('title');
    }
  });

  it('reads a day cached before its chances existed', () => {
    show({
      daily_forecast: [day({ precipitation_percent: undefined, thunderstorm_percent: undefined })],
    });
    expect(screen.queryByText('70%')).toBeNull();
  });
});
