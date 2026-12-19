/**
 * useDeviceKeyActs — what both key sections share: one act at a time, a re-read after each that
 * never turns a done act into a failure, and the secret of a key just made held until the person
 * closes it.
 */

import { act, renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { ExternalAccessAct } from '@/types/external-access';
import { useDeviceKeyActs } from '../useDeviceKeyActs';

function deferred(): { promise: Promise<void>; resolve: () => void } {
  let resolve: () => void = () => undefined;
  const promise = new Promise<void>(done => {
    resolve = done;
  });
  return { promise, resolve };
}

describe('useDeviceKeyActs', () => {
  it('ignores a second act while one is on its way, then reads the view once', async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() => useDeviceKeyActs(refetch));
    const first = deferred();
    const second = vi.fn().mockResolvedValue(undefined);
    let firstAct: Promise<ExternalAccessAct> | undefined;
    let secondAct: Promise<ExternalAccessAct> | undefined;

    act(() => {
      firstAct = result.current.act(() => first.promise);
    });
    expect(result.current.acting).toBe(true);
    act(() => {
      secondAct = result.current.act(second);
    });

    await expect(secondAct).resolves.toEqual({ done: true });
    expect(second).not.toHaveBeenCalled();
    await act(async () => {
      first.resolve();
      await firstAct;
    });
    expect(result.current.acting).toBe(false);
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('answers the failure of an act and reads nothing again', async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() => useDeviceKeyActs(refetch));
    const refused = new Error('refused');
    let outcome: ExternalAccessAct | undefined;

    await act(async () => {
      outcome = await result.current.act(() => Promise.reject(refused));
    });

    expect(outcome).toEqual({ done: false, error: refused });
    expect(refetch).not.toHaveBeenCalled();
    expect(result.current.acting).toBe(false);
  });

  it('keeps an act done when the re-read after it fails', async () => {
    const refetch = vi.fn().mockRejectedValue(new Error('offline'));
    const { result } = renderHook(() => useDeviceKeyActs(refetch));
    let outcome: ExternalAccessAct | undefined;

    await act(async () => {
      outcome = await result.current.act(() => Promise.resolve());
    });

    expect(outcome).toEqual({ done: true });
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('holds the secret a made key answers until the person closes it', async () => {
    const { result } = renderHook(() => useDeviceKeyActs(vi.fn().mockResolvedValue(undefined)));

    await act(async () => {
      await result.current.issue(() => Promise.resolve({ secret: 'lak_shown_once' }));
    });
    expect(result.current.secret).toBe('lak_shown_once');
    act(() => result.current.clearSecret());

    expect(result.current.secret).toBeNull();
  });

  it('keeps no secret when the answer carries none', async () => {
    const { result } = renderHook(() => useDeviceKeyActs(vi.fn().mockResolvedValue(undefined)));

    await act(async () => {
      await result.current.issue(() => Promise.resolve({}));
      await result.current.issue(() => Promise.resolve(undefined));
    });

    expect(result.current.secret).toBeNull();
  });
});
