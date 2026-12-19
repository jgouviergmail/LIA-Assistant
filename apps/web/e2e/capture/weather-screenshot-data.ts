/**
 * The Weather page (ADR-397) in the public campaign: Lyon on the campaign's Monday morning, sun
 * then afternoon thunderstorms, with an official warning in force. Every value is fictional and
 * typed by the page's own payload; the warning names a demonstration service, never a real
 * authority.
 */
import type {
  WeatherPageHour,
  WeatherPageResponse,
  WeatherPageDay,
} from '../../src/types/weather-page';
import type { LandingProofRoute } from './landing-proof-data';

/** The Weather page's shot: its file name, distinct from the chat's weather card. */
export const WEATHER_NAMES = ['weather-page'] as const;

/** The capture's clock, 09:30 in Lyon. */
const GENERATED_AT = '2026-10-12T07:30:00Z';

/** The next 24 hours from 10:00, sun until the early afternoon, then storms and showers. */
const HOURS: WeatherPageHour[] = Array.from({ length: 24 }, (_, index) => {
  const hour = (10 + index) % 24;
  const temperature = [
    17, 19, 20, 21, 22, 21, 19, 17, 16, 16, 15, 14, 13, 13, 12, 12, 11, 11, 11, 10, 11, 12, 14, 16,
  ][index];
  const storm = hour >= 15 && hour <= 18;
  const shower = hour === 19 || hour === 20;
  const night = hour >= 20 || hour < 8;
  return {
    starts_at: new Date(Date.UTC(2026, 9, 12, 8 + index)).toISOString(),
    time_local: `${String(hour).padStart(2, '0')}:00`,
    temperature_c: temperature,
    feels_like_c: temperature - (storm ? 2 : 1),
    condition_code: storm
      ? 'Thunderstorm'
      : shower
        ? 'Rain'
        : night
          ? 'Clear'
          : hour <= 13
            ? 'Clear'
            : 'Clouds',
    description: storm
      ? 'Thunderstorms'
      : shower
        ? 'Light rain'
        : night
          ? 'Clear sky'
          : hour <= 13
            ? 'Sunny'
            : 'Partly cloudy',
    is_day: !night,
    precipitation_percent: storm ? [55, 70, 65, 40][hour - 15] : shower ? 30 : hour === 14 ? 20 : 5,
    wind_kmh: storm ? 28 : 12,
  };
});

const DAY_PLAN: [string, number, number, string, string, number, number][] = [
  ['2026-10-12', 11, 22, 'Thunderstorm', 'Sun, then afternoon thunderstorms', 70, 45],
  ['2026-10-13', 10, 18, 'Rain', 'Showers in the morning', 60, 10],
  ['2026-10-14', 9, 19, 'Clouds', 'Mostly cloudy', 15, 0],
  ['2026-10-15', 8, 20, 'Clear', 'Sunny', 0, 0],
  ['2026-10-16', 9, 21, 'Clear', 'Sunny and mild', 0, 0],
  ['2026-10-17', 11, 20, 'Clouds', 'Clouds in the afternoon', 20, 0],
  ['2026-10-18', 12, 17, 'Rain', 'Rain at times', 75, 5],
  ['2026-10-19', 10, 16, 'Rain', 'Showers', 55, 0],
  ['2026-10-20', 8, 17, 'Clouds', 'Bright intervals', 10, 0],
  ['2026-10-21', 7, 18, 'Clear', 'Sunny', 0, 0],
];

const DAYS: WeatherPageDay[] = DAY_PLAN.map(
  ([date, low, high, code, description, rain, storm]) => ({
    date_iso: date,
    temp_min_c: low,
    temp_max_c: high,
    condition_code: code,
    description,
    precipitation_percent: rain,
    thunderstorm_percent: storm,
    sunrise_local: '07:58',
    sunset_local: '18:52',
  })
);

export const WEATHER_PAGE: WeatherPageResponse = {
  status: 'ok',
  error_code: null,
  generated_at: GENERATED_AT,
  cost: null,
  data: {
    place: { name: 'Lyon', source: 'last_known' },
    today_iso: '2026-10-12',
    now: {
      temperature_c: 16.4,
      feels_like_c: 15.8,
      condition_code: 'Clear',
      description: 'Sunny',
      is_day: true,
      humidity_percent: 62,
      dew_point_c: 9.1,
      pressure_hpa: 1012,
      visibility_km: 18,
      uv_index: 3,
      cloud_cover_percent: 12,
      wind_kmh: 11,
      gust_kmh: 24,
      wind_degrees: 200,
      wind_cardinal: 'SW',
      precipitation_percent: 5,
      rain_last_hour_mm: 0,
      thunderstorm_percent: 45,
      wind_chill_c: null,
      heat_index_c: null,
      change_24h_c: 2.1,
      precipitation_24h_mm: 0.4,
    },
    today: {
      temp_min_c: 11,
      temp_max_c: 22,
      sunrise_local: '07:58',
      sunset_local: '18:52',
      moon_phase: 'waning_crescent',
    },
    hours: HOURS,
    days: DAYS,
    official_alerts: {
      state: 'used',
      truncated: false,
      alerts: [
        {
          title: 'Thunderstorm warning: hail and strong gusts possible this afternoon',
          severity: 'MODERATE',
          event_type: 'THUNDERSTORM',
          starts_at: '2026-10-12T12:00:00Z',
          ends_at: '2026-10-12T19:00:00Z',
          starts_local: '14:00',
          starts_date_iso: '2026-10-12',
          ends_local: '21:00',
          ends_date_iso: '2026-10-12',
          in_force: true,
          source_name: 'Weather service · demo',
          source_url: 'https://example.test/weather-warnings',
        },
      ],
    },
  },
};

/** The card's emoji for a condition, when its own drawing has none. */
const CARD_EMOJI: Record<string, string> = {
  clear: '☀️',
  clouds: '☁️',
  rain: '🌧️',
  thunderstorm: '⛈️',
};

/**
 * The dashboard's weather card, read from the page's own forecast: the same sunny morning, the
 * same afternoon storms and the same warning wherever the gallery shows Lyon's weather. The
 * card speaks the briefing's vocabulary (OWM « main » codes, lower case; a fraction of rain).
 */
export function weatherCardFields() {
  const page = WEATHER_PAGE.data;
  if (!page) throw new Error('The Weather page fixture carries its forecast');
  const code = (value: string) => value.toLowerCase();
  const known = (value: number | null) => {
    if (value === null)
      throw new Error('The Weather page fixture states every figure the card shows');
    return value;
  };
  return {
    location_city: page.place.name,
    temperature_c: Math.round(known(page.now.temperature_c)),
    feels_like_c: Math.round(known(page.now.feels_like_c)),
    description: page.now.description,
    condition_code: code(page.now.condition_code),
    icon_emoji: CARD_EMOJI[code(page.now.condition_code)],
    wind_speed_kmh: page.now.wind_kmh,
    wind_direction_cardinal: page.now.wind_cardinal,
    precipitation_probability: known(page.days[0].precipitation_percent) / 100,
    temperature_min_c: page.today.temp_min_c,
    temperature_max_c: page.today.temp_max_c,
    // The storms the hours announce, from their first hour.
    forecast_alert: { kind: 'thunderstorm' as const, time: '15:00' },
    official_alerts: page.official_alerts,
    today_iso: page.today_iso,
    sunrise_local: page.today.sunrise_local,
    sunset_local: page.today.sunset_local,
    hourly_forecast: page.hours.map(hour => ({
      starts_at: hour.starts_at,
      time_local: hour.time_local,
      temperature_c: hour.temperature_c,
      precipitation_percent: hour.precipitation_percent,
      condition_code: code(hour.condition_code),
    })),
    daily_forecast: page.days.slice(0, 5).map(day => ({
      date_iso: day.date_iso,
      temp_min_c: day.temp_min_c,
      temp_max_c: day.temp_max_c,
      condition_code: code(day.condition_code),
      icon_emoji: CARD_EMOJI[code(day.condition_code)],
      precipitation_percent: day.precipitation_percent,
      thunderstorm_percent: day.thunderstorm_percent,
    })),
  };
}

export function weatherScreenshotRoutes(): LandingProofRoute[] {
  return [{ url: { regex: '\\/api\\/v1\\/briefing\\/weather(?:\\?.*)?$' }, json: WEATHER_PAGE }];
}
