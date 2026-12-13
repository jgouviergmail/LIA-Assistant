import { expect, it, vi } from 'vitest';
import { readWorldEnvironment, atmosphereAt, worldEnvironmentSchema } from '../atmosphere';

it('uses the server anchor and native timezone even when the device civil clock is wrong', () => {
  const now = Date.parse('2026-10-23T00:00:00Z');
  const context = readWorldEnvironment(
    { server_time: now / 1000, timezone: 'Europe/Paris', weather: null },
    50
  );
  const wrongClock = vi.spyOn(Date, 'now').mockReturnValue(0);
  expect(atmosphereAt(context, 1050).phase).toBe('night');
  expect(atmosphereAt(context, 1050).weather).toBe('neutral');
  wrongClock.mockRestore();
});

it('drops stale or future weather and rejects malformed context without inventing a climate', () => {
  const now = Date.parse('2026-10-23T12:00:00Z');
  const context = readWorldEnvironment(
    {
      server_time: now / 1000,
      timezone: 'UTC',
      weather: {
        temperature_c: 12,
        condition_code: 'Rain',
        wind_speed_kmh: 4,
        observed_at: new Date(now - 60_000).toISOString(),
        expires_at: new Date(now + 1000).toISOString(),
      },
    },
    0
  );
  expect(atmosphereAt(context, 500).weather).toBe('rain');
  expect(atmosphereAt(context, 1001).weather).toBe('neutral');
  // A malformed context never reaches the anchor: the reader's door refuses it.
  expect(
    worldEnvironmentSchema.safeParse({ server_time: Number.NaN, timezone: 'PRIVATE_BAD' }).success
  ).toBe(false);
  expect(atmosphereAt(null, 0).phase).toBe('unknown');
});

it('lets the night fall at the sunset the companion reads (ADR-294, 2026-12-11)', () => {
  // Paris, 11 December, 17:30: the civil clock says afternoon, the sun set at 16:53.
  const now = Date.parse('2026-12-11T16:30:00Z');
  const sun = [
    { sunrise: '2026-12-11T07:39:00Z', sunset: '2026-12-11T15:53:00Z' },
    { sunrise: '2026-12-12T07:40:00Z', sunset: '2026-12-12T15:53:00Z' },
  ];
  const withSun = readWorldEnvironment(
    { server_time: now / 1000, timezone: 'Europe/Paris', weather: null, sun },
    0
  );
  const withoutSun = readWorldEnvironment(
    { server_time: now / 1000, timezone: 'Europe/Paris', weather: null },
    0
  );

  expect(atmosphereAt(withSun, 0).phase).toBe('night');
  expect(atmosphereAt(withoutSun, 0).phase).toBe('afternoon');
  expect(
    worldEnvironmentSchema.safeParse({ server_time: 1, timezone: 'UTC', weather: null, sun })
      .success
  ).toBe(true);
});
