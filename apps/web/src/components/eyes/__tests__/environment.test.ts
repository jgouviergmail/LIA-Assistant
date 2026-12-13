import { describe, expect, it } from 'vitest';
import { dayPhaseAt, parseEnvironment, skyAt, weatherAt, weatherFlagsAt } from '../environment';

const now = Date.parse('2026-09-21T12:00:00Z');
const payload = (temperature_c = 20, condition_code = 'Clear', wind_speed_kmh = 0) => ({
  timezone: 'Europe/Paris',
  weather: {
    temperature_c,
    condition_code,
    wind_speed_kmh,
    observed_at: new Date(now - 1000).toISOString(),
    expires_at: new Date(now + 1000).toISOString(),
  },
});
const environmentOf = (input: unknown) =>
  parseEnvironment(input, { method: 'GET', endpoint: '/briefing/companion-context' });

describe('weather is evidence, not a randomly selected decoration', () => {
  it.each([
    [-0.01, 'freezing'],
    [0, 'cold'],
    [9.99, 'cold'],
    [10, null],
    [26, null],
    [26.01, 'hot'],
    [30, 'hot'],
    [30.01, 'heat'],
  ] as const)('respects the requested temperature boundary at %s', (temperature, expected) => {
    expect(weatherAt(environmentOf(payload(temperature)), now)).toBe(expected);
  });
  it.each([
    ['Rain', 'rain'],
    ['Drizzle', 'rain'],
    ['Thunderstorm', 'storm'],
    ['Snow', 'snow'],
    ['Fog', 'fog'],
    ['Mist', 'fog'],
    ['Haze', 'fog'],
    ['Smoke', 'fog'],
    ['Dust', 'fog'],
    ['Sand', 'fog'],
    ['Ash', 'fog'],
    ['Squall', 'wind'],
    ['Tornado', 'wind'],
    ['Clouds', null],
    ['Unknown', null],
    ['__proto__', null],
  ] as const)('reads current %s without using a forecast', (condition, expected) => {
    expect(weatherAt(environmentOf(payload(20, condition)), now)).toBe(expected);
  });
  it('picks one weather intention and gives hazardous conditions precedence', () => {
    expect(weatherAt(environmentOf(payload(-5, 'Thunderstorm', 80)), now)).toBe('storm');
    expect(weatherAt(environmentOf(payload(28, 'Clear', 45)), now)).toBe('wind');
    expect(weatherAt(environmentOf(payload(20, 'Clear', 39)), now)).toBeNull();
  });
  it('expires at the observation deadline and rejects future observations', () => {
    const context = environmentOf(payload());
    expect(weatherAt(context, now + 1000)).toBeNull();
    expect(weatherAt(context, now - 2000)).toBeNull();
    expect(weatherAt(null, now)).toBeNull();
  });
  it.each([
    null,
    [],
    {},
    { timezone: 'Mars/Crater' },
    payload(NaN),
    payload(Infinity),
    payload(100),
  ])('rejects malformed context without animating made-up weather', input => {
    expect(environmentOf(input)).toBeNull();
  });
  it('accepts an explicitly absent weather observation', () => {
    expect(environmentOf({ timezone: 'UTC', weather: null })).toEqual({
      timezone: 'UTC',
      weather: null,
    });
  });
  it('accepts unavailable wind without inventing a gust', () => {
    const input = payload(8);
    expect(
      weatherAt(
        environmentOf({ ...input, weather: { ...input.weather, wind_speed_kmh: null } }),
        now
      )
    ).toBe('cold');
  });
});

describe('the sky of an ordinary day', () => {
  it.each([
    ['Clear', 'clear'],
    ['Clouds', 'clouds'],
    ['Rain', null],
    ['Snow', null],
    ['Fog', null],
    ['Unknown', null],
    ['__proto__', null],
  ] as const)('reads a current %s sky as %s', (condition, expected) => {
    expect(skyAt(environmentOf(payload(20, condition)), now)).toBe(expected);
  });

  it('keeps the sky apart from the weather a face plays: a clear day is no condition', () => {
    const context = environmentOf(payload(28, 'Clear'));
    expect(skyAt(context, now)).toBe('clear');
    expect(weatherFlagsAt(context, now)).toEqual(['hot']);
    expect(weatherAt(context, now)).toBe('hot');
  });

  it('forgets the sky with the rest of the observation, at its deadline', () => {
    const context = environmentOf(payload(20, 'Clouds'));
    expect(skyAt(context, now + 1000)).toBeNull();
    expect(skyAt(context, now - 2000)).toBeNull();
    expect(skyAt(null, now)).toBeNull();
  });
});

describe('independent current weather conditions', () => {
  it('publishes cumulative weather tokens from the same observed snapshot', () => {
    expect(weatherFlagsAt).toBeTypeOf('function');
    const context = environmentOf(payload(8, 'Rain', 45));
    const flags = weatherFlagsAt(context, now);
    expect(flags).toEqual(['rain', 'wind', 'cold']);
    expect(Object.isFrozen(flags)).toBe(true);
    expect(weatherAt(context, now)).toBe('rain');
    expect(context?.weather).toEqual(payload(8, 'Rain', 45).weather);
  });

  it.each([
    [-5, 'Thunderstorm', 80, ['storm', 'wind', 'cold', 'freezing']],
    [32, 'Rain', 45, ['rain', 'wind', 'hot', 'heat']],
    [28, 'Fog', 0, ['fog', 'hot']],
    [8, 'Snow', 0, ['snow', 'cold']],
    [8, 'Squall', 45, ['wind', 'cold']],
    [8, '__proto__', 0, ['cold']],
  ] as const)('retains compatible evidence at %s°C/%s', (temperature, condition, wind, flags) => {
    expect(weatherFlagsAt(environmentOf(payload(temperature, condition, wind)), now)).toEqual(
      flags
    );
  });

  it('keeps cold and hot exclusive while retaining their additional extreme-condition props', () => {
    expect(weatherFlagsAt(environmentOf(payload(-5)), now)).toEqual(['cold', 'freezing']);
    expect(weatherAt(environmentOf(payload(-5)), now)).toBe('freezing');
    expect(weatherFlagsAt(environmentOf(payload(32)), now)).toEqual(['hot', 'heat']);
    expect(weatherAt(environmentOf(payload(32)), now)).toBe('heat');
    expect(weatherFlagsAt(environmentOf(payload(20, 'Clear', 39.99)), now)).toEqual([]);
    expect(weatherFlagsAt(environmentOf(payload(20, 'Clear', 40)), now)).toEqual(['wind']);
    expect(weatherFlagsAt(environmentOf(payload(0)), now)).toEqual(['cold']);
    expect(weatherFlagsAt(environmentOf(payload(10)), now)).toEqual([]);
    expect(weatherFlagsAt(environmentOf(payload(26)), now)).toEqual([]);
    expect(weatherFlagsAt(environmentOf(payload(30)), now)).toEqual(['hot']);
    const input = payload(8, 'Rain');
    expect(
      weatherFlagsAt(
        environmentOf({ ...input, weather: { ...input.weather, wind_speed_kmh: null } }),
        now
      )
    ).toEqual(['rain', 'cold']);
  });

  it('reuses canonical arrays when evidence and timestamps change without changing conditions', () => {
    const first = weatherFlagsAt(environmentOf(payload(8, 'Rain', 45)), now);
    const another = payload(9, 'Drizzle', 50);
    another.weather.observed_at = new Date(now - 500).toISOString();
    expect(weatherFlagsAt(environmentOf(another), now + 100)).toBe(first);
    expect(weatherFlagsAt(environmentOf(payload(8, 'Rain', 39)), now)).not.toBe(first);
    expect(weatherFlagsAt(null, now)).toBe(weatherFlagsAt(environmentOf(payload(20)), now));
  });

  it('drops all weather together at expiry or before observation while retaining civil night', () => {
    const context = environmentOf({ ...payload(8, 'Rain', 45), timezone: 'Pacific/Auckland' });
    expect(weatherFlagsAt(context, now - 1000)).toEqual(['rain', 'wind', 'cold']);
    expect(weatherFlagsAt(context, now - 1001)).toEqual([]);
    expect(weatherFlagsAt(context, now + 999)).toEqual(['rain', 'wind', 'cold']);
    expect(weatherFlagsAt(context, now + 1000)).toEqual([]);
    expect(dayPhaseAt(now + 1000, context?.timezone ?? 'UTC')).toBe('night');
    expect(weatherFlagsAt(null, now)).toEqual([]);
    expect(weatherFlagsAt(environmentOf({ timezone: 'UTC', weather: null }), now)).toEqual([]);
  });

  it.each([NaN, Infinity, -Infinity])('rejects invalid clock %s without invented props', clock => {
    expect(weatherFlagsAt(environmentOf(payload(8, 'Rain', 45)), clock)).toEqual([]);
  });
});

describe('local time of day', () => {
  it.each([
    [4, 'night'],
    [5, 'dawn'],
    [8, 'morning'],
    [12, 'noon'],
    [16, 'afternoon'],
    [20, 'evening'],
    [23, 'night'],
  ] as const)('reads local hour %s as %s', (hour, expected) => {
    expect(dayPhaseAt(Date.UTC(2026, 8, 21, hour), 'UTC')).toBe(expected);
  });
  it('uses the account timezone across midnight rather than the device timezone', () => {
    expect(dayPhaseAt(now, 'Pacific/Auckland')).toBe('night');
    expect(dayPhaseAt(now, 'America/Los_Angeles')).toBe('dawn');
  });
  it('reuses the current civil minute and degrades invalid clock inputs safely', () => {
    expect(dayPhaseAt(now, 'UTC')).toBe('noon');
    expect(dayPhaseAt(now + 999, 'UTC')).toBe('noon');
    expect(dayPhaseAt(now, 'unknown/zone')).toBe('noon');
    expect(dayPhaseAt(NaN, 'UTC')).toBe('noon');
  });
});

/**
 * The night follows the sun LIA read at the person's place (owner request 2026-12-11): the
 * civil bands drew a sun at 17:30 on a December evening in Paris, an hour after sunset.
 * Paris, 11 December: sunrise 08:39, sunset 16:53 local (07:39Z, 15:53Z).
 * Paris, 21 June: sunrise 05:46, sunset 21:58 local (03:46Z, 19:58Z).
 */
describe('the night follows the sun LIA read', () => {
  const winter = [
    { sunrise: '2026-12-11T07:39:00Z', sunset: '2026-12-11T15:53:00Z' },
    { sunrise: '2026-12-12T07:40:00Z', sunset: '2026-12-12T15:53:00Z' },
  ];
  const summer = [{ sunrise: '2026-06-21T03:46:00Z', sunset: '2026-06-21T19:58:00Z' }];
  const at = (iso: string) => Date.parse(iso);

  it.each([
    // An hour after sunset, the civil clock still says afternoon: the sun says night.
    ['2026-12-11T16:30:00Z', 'night', 'afternoon'],
    ['2026-12-11T15:53:00Z', 'night', 'afternoon'],
    ['2026-12-11T15:52:59Z', 'evening', 'afternoon'],
    ['2026-12-11T15:00:00Z', 'evening', 'afternoon'],
    // Before sunrise, the civil clock already says morning: the sun says night.
    ['2026-12-11T07:00:00Z', 'night', 'morning'],
    ['2026-12-11T07:39:00Z', 'dawn', 'morning'],
    ['2026-12-11T08:30:00Z', 'dawn', 'morning'],
    ['2026-12-11T09:00:00Z', 'morning', 'morning'],
    ['2026-12-11T11:46:00Z', 'noon', 'noon'],
    ['2026-12-11T13:30:00Z', 'afternoon', 'afternoon'],
    // The night between two kept days ends at the next sunrise.
    ['2026-12-11T23:30:00Z', 'night', 'night'],
    ['2026-12-12T07:41:00Z', 'dawn', 'morning'],
  ] as const)('reads %s in Paris as %s (civil: %s)', (iso, sunPhase, civilPhase) => {
    expect(dayPhaseAt(at(iso), 'Europe/Paris', winter)).toBe(sunPhase);
    expect(dayPhaseAt(at(iso), 'Europe/Paris')).toBe(civilPhase);
  });

  it.each([
    // A long June day: the civil evening starts at 20:00 while the sun is high until
    // 20:58, and still draws a day's light at 21:59, a minute after sunset.
    ['2026-06-21T18:00:00Z', 'afternoon', 'evening'],
    ['2026-06-21T19:30:00Z', 'evening', 'evening'],
    ['2026-06-21T19:59:00Z', 'night', 'evening'],
    // The night after the last kept sunset is said until about the next sunrise.
    ['2026-06-21T20:30:00Z', 'night', 'night'],
    ['2026-06-21T03:00:00Z', 'night', 'dawn'],
    ['2026-06-21T04:00:00Z', 'dawn', 'dawn'],
    ['2026-06-21T11:52:00Z', 'noon', 'noon'],
  ] as const)('reads a summer %s as %s (civil: %s)', (iso, sunPhase, civilPhase) => {
    expect(dayPhaseAt(at(iso), 'Europe/Paris', summer)).toBe(sunPhase);
    expect(dayPhaseAt(at(iso), 'Europe/Paris')).toBe(civilPhase);
  });

  it('says no night past the day after the last kept sunset', () => {
    // 22 June, 04:00Z: a day after the kept sunrise, the next one is unknown — civil.
    expect(dayPhaseAt(at('2026-06-22T04:00:00Z'), 'Europe/Paris', summer)).toBe('dawn');
    expect(dayPhaseAt(at('2026-06-22T11:00:00Z'), 'Europe/Paris', summer)).toBe('noon');
  });

  it('keeps dawn and evening apart on a day shorter than two hours', () => {
    const short = [{ sunrise: '2026-12-11T10:00:00Z', sunset: '2026-12-11T11:30:00Z' }];
    expect(dayPhaseAt(at('2026-12-11T10:30:00Z'), 'Europe/Oslo', short)).toBe('dawn');
    expect(dayPhaseAt(at('2026-12-11T10:46:00Z'), 'Europe/Oslo', short)).toBe('evening');
  });

  it('falls back to the civil clock when no kept day speaks of now', () => {
    // Every kept sun has set, or the next sunrise is more than a day away: no guess.
    expect(dayPhaseAt(at('2026-12-13T12:00:00Z'), 'Europe/Paris', winter)).toBe('noon');
    const far = [{ sunrise: '2026-12-20T07:45:00Z', sunset: '2026-12-20T15:55:00Z' }];
    expect(dayPhaseAt(at('2026-12-11T16:30:00Z'), 'Europe/Paris', far)).toBe('afternoon');
    expect(dayPhaseAt(at('2026-12-11T16:30:00Z'), 'Europe/Paris', [])).toBe('afternoon');
  });

  it('ignores a day whose times are unreadable or impossible', () => {
    const broken = [
      { sunrise: 'not a date', sunset: '2026-12-11T15:53:00Z' },
      { sunrise: '2026-12-11T15:53:00Z', sunset: '2026-12-11T07:39:00Z' },
      ...winter,
    ];
    expect(dayPhaseAt(at('2026-12-11T16:30:00Z'), 'Europe/Paris', broken)).toBe('night');
  });

  it('reads the sun the environment answer carries, and an answer without it', () => {
    const context = environmentOf({ ...payload(8, 'Clear'), sun: winter });
    expect(context?.sun).toEqual(winter);
    expect(dayPhaseAt(at('2026-12-11T16:30:00Z'), 'Europe/Paris', context?.sun)).toBe('night');
    // A server that predates the sun still answers a readable environment.
    expect(environmentOf(payload(8, 'Clear'))?.sun).toBeUndefined();
    expect(environmentOf({ ...payload(8), sun: [{ sunrise: 1, sunset: 2 }] })).toBeNull();
  });
});
