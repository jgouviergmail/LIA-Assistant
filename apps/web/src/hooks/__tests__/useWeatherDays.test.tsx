/**
 * The agenda's weather: one reading per visit and per day, only once a view wants it.
 *
 * The server bills and records each reading as the weather page's (owner, 2026-11-26),
 * so switching views must never read again; a day before today is never drawn; any
 * answer but a reading is no weather at all.
 */
import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { WeatherDaysResponse, WeatherPageDay } from '@/types/weather-page';

const { useAuth, get } = vi.hoisted(() => ({ useAuth: vi.fn(), get: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { get } };
});
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
import { useWeatherDays } from '../useWeatherDays';

const TODAY = '2026-11-26';

function day(date: string, overrides: Partial<WeatherPageDay> = {}): WeatherPageDay {
  return {
    date_iso: date,
    temp_min_c: 3.4,
    temp_max_c: 7.6,
    condition_code: 'Rain',
    description: 'Averses',
    precipitation_percent: 60,
    thunderstorm_percent: null,
    sunrise_local: null,
    sunset_local: null,
    ...overrides,
  };
}

function reading(days: WeatherPageDay[]): WeatherDaysResponse {
  return {
    status: 'ok',
    error_code: null,
    generated_at: '2026-11-26T05:00:00Z',
    data: { place: { name: 'Annecy', source: 'home' }, days },
    cost: null,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  useAuth.mockReturnValue({ user: { id: 'one' } });
});

describe('useWeatherDays', () => {
  it('reads nothing while no view wants the weather', async () => {
    renderHook(() => useWeatherDays(false, TODAY));
    await act(async () => {});

    expect(get).not.toHaveBeenCalled();
  });

  it('reads the days once and drops days before today', async () => {
    get.mockResolvedValue(reading([day('2026-11-25'), day(TODAY), day('2026-11-27')]));

    const { result } = renderHook(() => useWeatherDays(true, TODAY));

    await waitFor(() => expect(result.current.weather).not.toBeNull());
    expect(get).toHaveBeenCalledTimes(1);
    expect(get.mock.calls[0][0]).toBe('/briefing/weather/days');
    expect([...(result.current.weather?.days.keys() ?? [])]).toEqual([TODAY, '2026-11-27']);
    expect(result.current.weather?.place).toEqual({ name: 'Annecy', source: 'home' });
  });

  it('never reads again when the views come and go the same day', async () => {
    get.mockResolvedValue(reading([day(TODAY)]));
    const { result, rerender } = renderHook(({ wanted }) => useWeatherDays(wanted, TODAY), {
      initialProps: { wanted: true },
    });
    await waitFor(() => expect(result.current.weather).not.toBeNull());

    rerender({ wanted: false });
    rerender({ wanted: true });
    await act(async () => {});

    expect(get).toHaveBeenCalledTimes(1);
    expect(result.current.weather?.days.has(TODAY)).toBe(true);
  });

  it('reads again on a new day', async () => {
    get.mockResolvedValue(reading([day(TODAY), day('2026-11-27')]));
    const { result, rerender } = renderHook(({ today }) => useWeatherDays(true, today), {
      initialProps: { today: TODAY },
    });
    await waitFor(() => expect(result.current.weather).not.toBeNull());

    rerender({ today: '2026-11-27' });

    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect([...(result.current.weather?.days.keys() ?? [])]).toEqual(['2026-11-27'])
    );
  });

  it.each([
    ['not configured', { status: 'not_configured', error_code: 'location_not_configured' }],
    ['an error', { status: 'error', error_code: 'rate_limited' }],
  ])('is no weather when the server answers %s', async (_label, answer) => {
    get.mockResolvedValue({ generated_at: '2026-11-26T05:00:00Z', data: null, ...answer });

    const { result } = renderHook(() => useWeatherDays(true, TODAY));
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    await act(async () => {});

    expect(result.current.weather).toBeNull();
  });

  it('is no weather when the request fails, and says nothing', async () => {
    get.mockRejectedValue(new Error('offline'));

    const { result } = renderHook(() => useWeatherDays(true, TODAY));
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    await act(async () => {});

    expect(result.current.weather).toBeNull();
  });

  it('is no weather when no day from today on was read', async () => {
    get.mockResolvedValue(reading([day('2026-11-25')]));

    const { result } = renderHook(() => useWeatherDays(true, TODAY));
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    await act(async () => {});

    expect(result.current.weather).toBeNull();
  });

  it('re-reads in place on refresh, a failure keeping what is shown', async () => {
    get.mockResolvedValueOnce(reading([day(TODAY, { temp_max_c: 7 })]));
    const { result } = renderHook(() => useWeatherDays(true, TODAY));
    await waitFor(() => expect(result.current.weather).not.toBeNull());

    get.mockResolvedValueOnce(reading([day(TODAY, { temp_max_c: 9 })]));
    await act(() => result.current.refresh());
    expect(result.current.weather?.days.get(TODAY)?.temp_max_c).toBe(9);

    get.mockRejectedValueOnce(new Error('offline'));
    await act(() => result.current.refresh());
    expect(result.current.weather?.days.get(TODAY)?.temp_max_c).toBe(9);
    expect(get).toHaveBeenCalledTimes(3);
  });

  it('an unasked re-read (a return to the page) leaves the weather alone', async () => {
    get.mockResolvedValue(reading([day(TODAY)]));
    const { result } = renderHook(() => useWeatherDays(true, TODAY));
    await waitFor(() => expect(result.current.weather).not.toBeNull());

    await act(() => result.current.refresh({ unasked: true }));

    expect(get).toHaveBeenCalledTimes(1);
  });

  it('a refresh before any view wanted the weather reads nothing', async () => {
    const { result } = renderHook(() => useWeatherDays(false, TODAY));

    await act(() => result.current.refresh());

    expect(get).not.toHaveBeenCalled();
  });
});
