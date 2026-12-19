/**
 * useWeatherPage — where the browser is goes with the weather page's read (owner 2026-12-14),
 * rounded to the place, and an opening reads ONCE: the read waits for the geolocation hook's
 * start-up, which ends on the browser's answer when it asks one, and never reopens.
 *
 * The geolocation states below are the hook's own (useGeolocation.test.ts proves them): a
 * retry clears the failure while it asks again, which must neither hide the reading on
 * screen nor read it again.
 */
import { renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

interface Geolocation {
  isEnabled: boolean;
  coordinates: { lat: number; lon: number } | null;
  error: string | null;
  permission: 'granted' | 'denied' | 'prompt' | 'unsupported';
  initialized: boolean;
}

const { get, geolocation } = vi.hoisted(() => {
  const off: Geolocation = {
    isEnabled: false,
    coordinates: null,
    error: null,
    permission: 'prompt',
    initialized: true,
  };
  return { get: vi.fn(), geolocation: { current: off } };
});
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { ...original.default, get } };
});
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'u-1' } }) }));
vi.mock('@/hooks/useGeolocation', () => ({ useGeolocation: () => geolocation.current }));

import { useWeatherPage } from '../useWeatherPage';

const OFF: Geolocation = {
  isEnabled: false,
  coordinates: null,
  error: null,
  permission: 'prompt',
  initialized: true,
};
/** On and granted, the start-up asking the browser: no answer yet. */
const ASKING: Geolocation = { ...OFF, isEnabled: true, permission: 'granted', initialized: false };
/** The start-up's answer was a failure. */
const FAILED: Geolocation = { ...ASKING, error: 'Request timeout', initialized: true };
/** A retry of the hook: the failure cleared while it asks again. */
const RETRYING: Geolocation = { ...FAILED, error: null };

function at(lat: number, lon: number): Geolocation {
  return { ...ASKING, coordinates: { lat, lon }, initialized: true };
}

const sent = (call: number) => get.mock.calls[call][1]?.params;
const settle = () => new Promise(resolve => setTimeout(resolve, 0));

beforeEach(() => {
  get.mockReset();
  get.mockResolvedValue({
    status: 'ok',
    error_code: null,
    generated_at: '2026-12-14T09:00:00Z',
    data: null,
    cost: null,
  });
  geolocation.current = OFF;
});

describe('useWeatherPage', () => {
  it('reads once, where the browser is: it waits for the start-up and its answer', async () => {
    // The hook has not read its preference yet: nothing leaves.
    geolocation.current = { ...OFF, initialized: false };
    const { result, rerender } = renderHook(() => useWeatherPage());
    await settle();
    expect(get).not.toHaveBeenCalled();
    // Waiting is a first load: the page draws its skeleton, never a failure.
    expect(result.current.loading).toBe(true);

    // On and granted, the position on its way: still nothing.
    geolocation.current = ASKING;
    rerender();
    await settle();
    expect(get).not.toHaveBeenCalled();

    geolocation.current = at(45.899123, 6.129876);
    rerender();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    expect(sent(0)).toEqual({ lat: 45.9, lon: 6.13 });
  });

  it('reads at once, with no position, when the start-up brought none', async () => {
    for (const none of [
      OFF,
      FAILED,
      // Turned on, but the browser was never asked: the start-up asks nothing.
      { ...OFF, isEnabled: true },
      { ...OFF, isEnabled: true, permission: 'denied' as const },
      { ...OFF, isEnabled: true, permission: 'unsupported' as const },
    ]) {
      get.mockClear();
      geolocation.current = none;
      const { unmount } = renderHook(() => useWeatherPage());
      await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
      expect(sent(0)).toBeUndefined();
      unmount();
    }
  });

  it('keeps the reading on screen, unread again, while the hook asks again', async () => {
    geolocation.current = FAILED;
    const { result, rerender } = renderHook(() => useWeatherPage());
    await waitFor(() => expect(result.current.data).toBeDefined());
    const shown = result.current.data;

    geolocation.current = RETRYING;
    rerender();
    await settle();
    expect(result.current.loading).toBe(false);
    expect(result.current.data).toBe(shown);

    // The retry failed again: nothing to read again either.
    geolocation.current = FAILED;
    rerender();
    await settle();
    expect(get).toHaveBeenCalledTimes(1);

    // It found the position: read there.
    geolocation.current = at(45.899123, 6.129876);
    rerender();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    expect(sent(1)).toEqual({ lat: 45.9, lon: 6.13 });
  });

  it('reads again when the person moved, never for a GPS wandering within the place', async () => {
    geolocation.current = at(45.8991, 6.1299);
    const { rerender } = renderHook(() => useWeatherPage());
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));

    // A few metres further: the same rounded place, no new (billed) reading.
    geolocation.current = at(45.9012, 6.1301);
    rerender();
    await settle();
    expect(get).toHaveBeenCalledTimes(1);

    // A few kilometres further: another place, read there.
    geolocation.current = at(45.95, 6.2);
    rerender();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    expect(sent(1)).toEqual({ lat: 45.95, lon: 6.2 });
  });
});
