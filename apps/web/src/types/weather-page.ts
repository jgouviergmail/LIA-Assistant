/**
 * The weather page's payload (`GET /briefing/weather`), mirrored from
 * `apps/api/src/domains/briefing/weather_page_schemas.py`.
 *
 * Every value is the provider's own, in the dashboard's units (km/h, Celsius),
 * and every time is on the person's clock; a value the provider did not give is
 * `null`, never a guessed zero. Labels are the client's: the payload carries codes.
 */
import type { CardStatus, OfficialAlertsData } from '@/types/briefing';
import type { RunCost } from '@/lib/run-cost';

/** Where the place comes from: the fresh last known position, or the home address. */
/** Where the read place comes from: `live` is the browser's position, for that read alone. */
export type WeatherPlaceSource = 'last_known' | 'home' | 'live';

export interface WeatherPagePlace {
  name: string | null;
  source: WeatherPlaceSource;
}

export interface WeatherPageNow {
  temperature_c: number | null;
  feels_like_c: number | null;
  /** OWM 'main' condition code. */
  condition_code: string;
  /** The provider's words, in the person's language. */
  description: string;
  is_day: boolean;
  humidity_percent: number | null;
  dew_point_c: number | null;
  pressure_hpa: number | null;
  visibility_km: number | null;
  uv_index: number | null;
  cloud_cover_percent: number | null;
  wind_kmh: number | null;
  gust_kmh: number | null;
  /** Where the wind blows FROM, degrees. */
  wind_degrees: number | null;
  /** 8-point compass CODE (N, NE, …), resolved through `wind_cardinal.<CODE>`. */
  wind_cardinal: string | null;
  precipitation_percent: number | null;
  rain_last_hour_mm: number | null;
  thunderstorm_percent: number | null;
  wind_chill_c: number | null;
  heat_index_c: number | null;
  change_24h_c: number | null;
  precipitation_24h_mm: number | null;
}

export interface WeatherPageToday {
  temp_min_c: number | null;
  temp_max_c: number | null;
  sunrise_local: string | null;
  sunset_local: string | null;
  /** Moon phase code ('waxing_crescent', …). */
  moon_phase: string | null;
}

export interface WeatherPageHour {
  starts_at: string;
  time_local: string;
  temperature_c: number;
  feels_like_c: number | null;
  condition_code: string;
  description: string;
  is_day: boolean;
  precipitation_percent: number | null;
  wind_kmh: number | null;
}

export interface WeatherPageDay {
  date_iso: string;
  temp_min_c: number;
  temp_max_c: number;
  condition_code: string;
  description: string;
  precipitation_percent: number | null;
  thunderstorm_percent: number | null;
  sunrise_local: string | null;
  sunset_local: string | null;
}

export interface WeatherPageData {
  place: WeatherPagePlace;
  /** The person's local date, 'YYYY-MM-DD'. */
  today_iso: string;
  now: WeatherPageNow;
  today: WeatherPageToday;
  hours: WeatherPageHour[];
  days: WeatherPageDay[];
  official_alerts: OfficialAlertsData;
}

interface WeatherReading<T> {
  status: CardStatus;
  error_code: string | null;
  generated_at: string;
  data: T | null;
  /** What the reading's act cost the platform (`RunCost`); null when nothing was read. */
  cost: RunCost | null;
}

export type WeatherPageResponse = WeatherReading<WeatherPageData>;

/** The provider's days alone (`GET /briefing/weather/days`), the agenda's weather. */
export interface WeatherDaysData {
  place: WeatherPagePlace;
  /** The provider's days, from the place's current day; each dated on the place's calendar. */
  days: WeatherPageDay[];
}

export type WeatherDaysResponse = WeatherReading<WeatherDaysData>;

export type OfficialAlertsPageResponse = WeatherReading<{
  today_iso: string;
  source: WeatherPlaceSource;
  official_alerts: OfficialAlertsData;
}>;
