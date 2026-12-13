/**
 * Passive ambient context: observed weather, the sun LIA read at the person's place, and the
 * account's civil clock — the night follows the sunset when the sun is known (owner request
 * 2026-12-11), the clock's fixed bands when it is not.
 */
import { tryReadAnswer, type AnswerOrigin } from '@/lib/server-answer';
import { z } from '@/lib/zod';

export type WeatherFeeling =
  | 'rain'
  | 'storm'
  | 'snow'
  | 'fog'
  | 'wind'
  | 'cold'
  | 'freezing'
  | 'hot'
  | 'heat';
export type DayPhase = 'dawn' | 'morning' | 'noon' | 'afternoon' | 'evening' | 'night';
/** The sky of an ordinary day: no condition the face plays, only what it sees. */
export type SkyCover = 'clear' | 'clouds';

function validTimezone(timezone: string): boolean {
  try {
    new Intl.DateTimeFormat('en', { timeZone: timezone });
    return true;
  } catch {
    return false;
  }
}

/** One day's sun at the person's place, as LIA read it from the provider's days. */
const sunDaySchema = z.object({
  sunrise: z.iso.datetime({ offset: true }),
  sunset: z.iso.datetime({ offset: true }),
});

/** The person's place as the API's companion and world reads carry it. */
export const companionEnvironmentSchema = z.object({
  timezone: z.string().max(100).refine(validTimezone),
  weather: z
    .object({
      temperature_c: z.number().min(-100).max(65),
      condition_code: z.string().min(1).max(32),
      wind_speed_kmh: z.number().min(0).max(500).nullable(),
      observed_at: z.iso.datetime({ offset: true }),
      expires_at: z.iso.datetime({ offset: true }),
    })
    .nullable(),
  // Optional: a server that predates the sun still answers a readable environment.
  sun: z.array(sunDaySchema).max(10).optional(),
});

export type SunDay = z.infer<typeof sunDaySchema>;

export type CompanionEnvironment = z.infer<typeof companionEnvironmentSchema>;

/**
 * The environment an answer carries, read through the door: refused is said, never guessed.
 *
 * @param input - The answer as its request returned it.
 * @param origin - The request it answers.
 * @returns The environment, or null when the page cannot read it.
 */
export function parseEnvironment(
  input: unknown,
  origin: AnswerOrigin
): CompanionEnvironment | null {
  return tryReadAnswer(companionEnvironmentSchema, input, origin);
}

const CONDITIONS: Readonly<Record<string, WeatherFeeling>> = {
  Rain: 'rain',
  Drizzle: 'rain',
  Thunderstorm: 'storm',
  Snow: 'snow',
  Fog: 'fog',
  Mist: 'fog',
  Haze: 'fog',
  Smoke: 'fog',
  Dust: 'fog',
  Sand: 'fog',
  Ash: 'fog',
  Squall: 'wind',
  Tornado: 'wind',
};

function freshWeatherAt(context: CompanionEnvironment | null, now: number) {
  const weather = context?.weather;
  if (!weather || !Number.isFinite(now)) return null;
  return now >= Date.parse(weather.observed_at) && now < Date.parse(weather.expires_at)
    ? weather
    : null;
}

function temperatureFeeling(temperature: number): WeatherFeeling | null {
  if (temperature < 0) return 'freezing';
  if (temperature < 10) return 'cold';
  if (temperature > 30) return 'heat';
  return temperature > 26 ? 'hot' : null;
}

// A bounded vocabulary gives at most 2^9 masks. Stable readonly arrays avoid
// retargeting the native rig merely because its context was sampled again.
const WEATHER_ORDER: readonly WeatherFeeling[] = [
  'rain',
  'storm',
  'snow',
  'fog',
  'wind',
  'cold',
  'freezing',
  'hot',
  'heat',
];
const weatherFlags = new Map<number, readonly WeatherFeeling[]>([[0, Object.freeze([])]]);
const weatherBit = (feeling: WeatherFeeling | null) =>
  feeling ? 1 << WEATHER_ORDER.indexOf(feeling) : 0;

function temperatureBits(temperature: number): number {
  const feeling = temperatureFeeling(temperature);
  const accompanying = feeling === 'freezing' ? 'cold' : feeling === 'heat' ? 'hot' : null;
  return weatherBit(feeling) | weatherBit(accompanying);
}

/** Independent evidence from one current observation; no forecast or invented climate. */
export function weatherFlagsAt(
  context: CompanionEnvironment | null,
  now: number
): readonly WeatherFeeling[] {
  const weather = freshWeatherAt(context, now);
  if (!weather) return weatherFlags.get(0)!;
  const condition = Object.hasOwn(CONDITIONS, weather.condition_code)
    ? CONDITIONS[weather.condition_code]
    : null;
  const wind = weather.wind_speed_kmh !== null && weather.wind_speed_kmh >= 40 ? 'wind' : null;
  const mask = weatherBit(condition) | weatherBit(wind) | temperatureBits(weather.temperature_c);
  const cached = weatherFlags.get(mask);
  if (cached) return cached;
  const flags = Object.freeze(WEATHER_ORDER.filter((_, index) => mask & (1 << index)));
  weatherFlags.set(mask, flags);
  return flags;
}

const SKIES: Readonly<Record<string, SkyCover>> = { Clear: 'clear', Clouds: 'clouds' };

/**
 * The sky of the current observation, apart from the weather a face plays: a
 * clear or cloudy day is no condition (`weatherFlagsAt` stays as it was), it is
 * a sky to draw. Same freshness as every other reading of the observation.
 */
export function skyAt(context: CompanionEnvironment | null, now: number): SkyCover | null {
  const weather = freshWeatherAt(context, now);
  if (!weather || !Object.hasOwn(SKIES, weather.condition_code)) return null;
  return SKIES[weather.condition_code];
}

/** Legacy dominant intention retains condition → wind → temperature precedence. */
export function weatherAt(
  context: CompanionEnvironment | null,
  now: number
): WeatherFeeling | null {
  const flags = weatherFlagsAt(context, now);
  const dominant = flags[0] ?? null;
  if (dominant === 'cold' && flags.includes('freezing')) return 'freezing';
  if (dominant === 'hot' && flags.includes('heat')) return 'heat';
  return dominant;
}

// One cached formatter/result, not an unbounded timezone registry or an Intl
// allocation per animation frame. A context read may run several times a second.
let clockCache: { timezone: string; minute: number; hour: number } | null = null;

export function localHourAt(now: number, timezone: string): number {
  if (!Number.isFinite(now)) return 12;
  const minute = Math.floor(now / 60_000);
  if (clockCache?.timezone === timezone && clockCache.minute === minute) return clockCache.hour;
  const zone = validTimezone(timezone) ? timezone : 'UTC';
  const hour = Number(
    new Intl.DateTimeFormat('en', { timeZone: zone, hour: 'numeric', hourCycle: 'h23' }).format(now)
  );
  clockCache = { timezone, minute, hour };
  return hour;
}

const DAY_MS = 86_400_000;
/** The first hour of a day's light is its dawn, the last its evening. */
const SUN_DAWN_MS = 60 * 60_000;
const SUN_EVENING_MS = 60 * 60_000;
/** Noon spans the hour and a half on each side of the sun's highest point. */
const SUN_NOON_HALF_MS = 90 * 60_000;

interface SunInstants {
  rise: number;
  set: number;
}

// Parsed once per answer, never per animation frame: the arrays are the store's own.
const parsedSuns = new WeakMap<readonly SunDay[], readonly SunInstants[]>();

function sunInstants(sun: readonly SunDay[]): readonly SunInstants[] {
  const known = parsedSuns.get(sun);
  if (known) return known;
  const days = sun
    .map(day => ({ rise: Date.parse(day.sunrise), set: Date.parse(day.sunset) }))
    // A day whose times are unreadable or impossible says nothing.
    .filter(day => day.rise < day.set && day.set - day.rise < DAY_MS)
    .sort((a, b) => a.rise - b.rise);
  parsedSuns.set(sun, days);
  return days;
}

/** The phase within a day's light, from its sunrise, its highest point and its sunset. */
function daylightPhase(now: number, day: SunInstants): DayPhase {
  const noon = (day.rise + day.set) / 2;
  if (now < Math.min(day.rise + SUN_DAWN_MS, noon)) return 'dawn';
  if (now >= Math.max(day.set - SUN_EVENING_MS, noon)) return 'evening';
  if (now < noon - SUN_NOON_HALF_MS) return 'morning';
  return now < noon + SUN_NOON_HALF_MS ? 'noon' : 'afternoon';
}

/** After a known sunset, the night lasts until about the next sunrise: a day after this one. */
function nightAfter(day: SunInstants | null, now: number): boolean {
  return day !== null && now < day.rise + DAY_MS;
}

/** The phase the kept sun says, or null when no kept day speaks of `now`. */
function solarPhase(now: number, sun: readonly SunDay[]): DayPhase | null {
  let previous: SunInstants | null = null;
  for (const day of sunInstants(sun)) {
    if (now >= day.set) {
      previous = day;
      continue;
    }
    if (now >= day.rise) return daylightPhase(now, day);
    // Before this day's sunrise: the night of its eve, unless it is too far to be.
    return day.rise - now <= DAY_MS || nightAfter(previous, now) ? 'night' : null;
  }
  return nightAfter(previous, now) ? 'night' : null;
}

/**
 * The phase of the day: by the sun LIA read at the person's place when it speaks of now
 * (owner request 2026-12-11) — night from sunset to sunrise, dawn the first hour of light,
 * evening the last — else by the account clock's civil bands.
 *
 * @param now - The instant, in epoch milliseconds.
 * @param timezone - The account's IANA timezone, for the civil bands.
 * @param sun - The kept days of sun, when the environment carries them.
 */
export function dayPhaseAt(now: number, timezone: string, sun?: readonly SunDay[]): DayPhase {
  const solar = sun?.length && Number.isFinite(now) ? solarPhase(now, sun) : null;
  if (solar) return solar;
  const hour = localHourAt(now, timezone);
  const bands: readonly [number, DayPhase][] = [
    [5, 'night'],
    [7, 'dawn'],
    [11, 'morning'],
    [14, 'noon'],
    [18, 'afternoon'],
    [22, 'evening'],
  ];
  return bands.find(([until]) => hour < until)?.[1] ?? 'night';
}
