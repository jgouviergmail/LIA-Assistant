import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { useAuth, get } = vi.hoisted(() => ({ useAuth: vi.fn(), get: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { get } };
});
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
import { useApplicationAccountQuery } from '../useApplicationAccountQuery';

beforeEach(() => {
  vi.clearAllMocks();
  useAuth.mockReturnValue({ user: { id: 'one' } });
});

describe('application account queries', () => {
  it('does not report a refresh failure when an acknowledged write supersedes its pending read', async () => {
    get.mockResolvedValueOnce({ value: 'initial' });
    const { result } = renderHook(() =>
      useApplicationAccountQuery<{ value: string }>('/news/preferences', 'test')
    );
    await waitFor(() => expect(result.current.data?.value).toBe('initial'));
    const pending = Promise.withResolvers<{ value: string }>();
    get.mockReturnValueOnce(pending.promise);
    let completed: Promise<boolean> | undefined;
    act(() => {
      completed = result.current.refetch().then(
        () => true,
        () => false
      );
    });
    act(() => {
      result.current.acceptData({ value: 'acknowledged' });
    });
    await act(async () => {
      pending.resolve({ value: 'older snapshot' });
      expect(await completed).toBe(true);
    });
    expect(result.current.data).toEqual({ value: 'acknowledged' });
  });
  it('accepts ordered server patches, cancels an older read and ignores an obsolete owner', async () => {
    get.mockResolvedValueOnce({ count: 1, note: 'first' });
    const { result, rerender } = renderHook(() =>
      useApplicationAccountQuery<{ count: number; note: string }>('/weather-alerts', 'test')
    );
    await waitFor(() => expect(result.current.data?.count).toBe(1));
    const pending = Promise.withResolvers<{ count: number; note: string }>();
    get.mockReturnValueOnce(pending.promise);
    let reading: Promise<boolean> | undefined;
    try {
      act(() => {
        reading = result.current.refetchVerified();
      });
      act(() => {
        result.current.acceptUpdate(current => current && { ...current, count: 2 });
        result.current.acceptUpdate(current => current && { ...current, note: 'saved' });
      });
      expect(result.current.data).toEqual({ count: 2, note: 'saved' });
      expect(result.current.loading).toBe(false);
      const obsolete = result.current.acceptUpdate;
      get.mockResolvedValueOnce({ count: 10, note: 'other account' });
      useAuth.mockReturnValue({ user: { id: 'two' } });
      rerender();
      await waitFor(() => expect(result.current.data?.count).toBe(10));
      act(() => expect(obsolete(() => ({ count: 9, note: 'late patch' }))).toBe(false));
    } finally {
      await act(async () => {
        pending.resolve({ count: 0, note: 'old read' });
        if (reading) expect(await reading).toBe(false);
      });
    }
    expect(result.current.data).toEqual({ count: 10, note: 'other account' });
  });

  it('hides the old account value while the new account is loading', async () => {
    get.mockResolvedValueOnce({ value: 'private-one' });
    let resolve: ((value: { value: string }) => void) | undefined;
    get.mockImplementationOnce(
      () =>
        new Promise<{ value: string }>(done => {
          resolve = done;
        })
    );
    const { result, rerender } = renderHook(() =>
      useApplicationAccountQuery<{ value: string }>('/briefing/preferences', 'test')
    );
    await waitFor(() => expect(result.current.data?.value).toBe('private-one'));
    useAuth.mockReturnValue({ user: { id: 'two' } });
    rerender();
    expect(result.current.data).toBeUndefined();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    await act(async () => {
      resolve?.({ value: 'private-two' });
    });
    expect(result.current.data?.value).toBe('private-two');
  });

  it('does not read account settings when logged out', async () => {
    useAuth.mockReturnValue({ user: null });
    const { result } = renderHook(() => useApplicationAccountQuery('/chat/shortcuts', 'test'));
    await act(async () => {
      await result.current.refetch();
    });
    expect(get).not.toHaveBeenCalled();
    expect(result.current.data).toBeUndefined();
  });

  it('requires a fresh value when returning to an earlier account lifetime', async () => {
    get.mockResolvedValueOnce({ value: 'previous-one' });
    get.mockImplementationOnce(() => new Promise(() => {}));
    get.mockImplementationOnce(() => new Promise(() => {}));
    const { result, rerender } = renderHook(() =>
      useApplicationAccountQuery<{ value: string }>('/chat/shortcuts', 'test')
    );
    await waitFor(() => expect(result.current.data?.value).toBe('previous-one'));
    useAuth.mockReturnValue({ user: { id: 'two' } });
    rerender();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    useAuth.mockReturnValue({ user: { id: 'one' } });
    rerender();
    expect(result.current.data).toBeUndefined();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(3));
    expect(result.current.data).toBeUndefined();
  });

  it('refuses an obsolete refresh callback before issuing HTTP for another account', async () => {
    get.mockResolvedValueOnce({ value: 'one' });
    const { result, rerender } = renderHook(() =>
      useApplicationAccountQuery<{ value: string }>('/chat/shortcuts', 'test')
    );
    await waitFor(() => expect(result.current.data?.value).toBe('one'));
    const obsolete = result.current.refetch;
    get.mockImplementationOnce(() => new Promise(() => {}));
    useAuth.mockReturnValue({ user: { id: 'two' } });
    rerender();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    await act(async () => {
      await obsolete();
    });
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('reports an unsuccessful reread while preserving the last verified value', async () => {
    get.mockResolvedValueOnce({ value: 'saved' });
    const { result } = renderHook(() =>
      useApplicationAccountQuery<{ value: string }>('/chat/shortcuts', 'test')
    );
    await waitFor(() => expect(result.current.data?.value).toBe('saved'));
    get.mockRejectedValueOnce(new Error('offline'));
    await act(async () => {
      await expect(result.current.refetch()).rejects.toThrow('Application state refresh failed');
    });
    expect(result.current.data?.value).toBe('saved');
    expect(result.current.error).toBeTruthy();
  });

  it('isolates functional local updates from data belonging to the previous lifetime', async () => {
    get.mockResolvedValueOnce({ count: 50 });
    const { result, rerender } = renderHook(() =>
      useApplicationAccountQuery<{ count: number }>('/connectors?fresh=true', 'test')
    );
    await waitFor(() => expect(result.current.data?.count).toBe(50));
    const obsolete = result.current.setData;
    useAuth.mockReturnValue({ user: { id: 'two' } });
    get.mockImplementationOnce(() => new Promise(() => {}));
    rerender();
    await act(async () => {
      result.current.setData(previous => ({ count: (previous?.count ?? 0) + 1 }));
    });
    expect(result.current.data?.count).toBe(1);
    await act(async () => {
      obsolete({ count: 100 });
    });
    expect(result.current.data?.count).toBe(1);
  });

  it('replaces a manual local update with the next verified reread', async () => {
    get.mockResolvedValueOnce({ count: 1 });
    const { result } = renderHook(() =>
      useApplicationAccountQuery<{ count: number }>('/connectors?fresh=true', 'test')
    );
    await waitFor(() => expect(result.current.data?.count).toBe(1));
    act(() => result.current.setData({ count: 2 }));
    expect(result.current.data?.count).toBe(2);
    get.mockResolvedValueOnce({ count: 3 });
    await act(async () => {
      await result.current.refetch();
    });
    expect(result.current.data?.count).toBe(3);
  });

  it('does not expose the former account error while the next account is still loading', async () => {
    get.mockRejectedValueOnce(new Error('private account one failure'));
    const { result, rerender } = renderHook(() =>
      useApplicationAccountQuery<{ value: string }>('/briefing/cards', 'test')
    );
    await waitFor(() => expect(result.current.error?.message).toBe('private account one failure'));
    get.mockImplementationOnce(() => new Promise(() => {}));
    useAuth.mockReturnValue({ user: { id: 'two' } });
    rerender();
    expect(result.current.error).toBeNull();
    await waitFor(() => {
      expect(get).toHaveBeenCalledTimes(2);
      expect(result.current.loading).toBe(true);
    });
  });

  it('accepts a current server success without letting an old account callback replace it', async () => {
    get.mockResolvedValueOnce({ value: 'one' });
    const { result, rerender } = renderHook(() =>
      useApplicationAccountQuery<{ value: string }>('/briefing/cards', 'test')
    );
    await waitFor(() => expect(result.current.data?.value).toBe('one'));
    const oldAccept = result.current.acceptData;
    get.mockImplementationOnce(() => new Promise(() => {}));
    useAuth.mockReturnValue({ user: { id: 'two' } });
    rerender();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    act(() => result.current.acceptData({ value: 'two POST' }));
    act(() => oldAccept({ value: 'one late POST' }));
    expect(result.current.data?.value).toBe('two POST');
    expect(result.current.error).toBeNull();
    expect(result.current.loading).toBe(false);
  });

  it("re-reads this account's answer as a refresh, never as a load", async () => {
    get.mockResolvedValueOnce({ value: 'shown' });
    const { result } = renderHook(() =>
      useApplicationAccountQuery<{ value: string }>('/weather-alerts', 'test')
    );
    await waitFor(() => expect(result.current.data?.value).toBe('shown'));
    const held = Promise.withResolvers<{ value: string }>();
    get.mockReturnValueOnce(held.promise);
    let reading!: Promise<void>;
    act(() => {
      reading = result.current.refetch();
    });
    expect(result.current.loading).toBe(false);
    expect(result.current.refreshing).toBe(true);
    expect(result.current.data?.value).toBe('shown');
    await act(async () => {
      held.resolve({ value: 'fresh' });
      await reading;
    });
    expect(result.current.refreshing).toBe(false);
    expect(result.current.data?.value).toBe('fresh');
  });

  it('reads a returning account as a load while its earlier answer stays hidden', async () => {
    get.mockResolvedValueOnce({ value: 'one' });
    const { result, rerender } = renderHook(() =>
      useApplicationAccountQuery<{ value: string }>('/weather-alerts', 'test')
    );
    await waitFor(() => expect(result.current.data?.value).toBe('one'));
    const second = Promise.withResolvers<{ value: string }>();
    get.mockReturnValueOnce(second.promise);
    useAuth.mockReturnValue({ user: { id: 'two' } });
    rerender();
    // The second account's read leaves before the first account comes back.
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    const back = Promise.withResolvers<{ value: string }>();
    get.mockReturnValueOnce(back.promise);
    useAuth.mockReturnValue({ user: { id: 'one' } });
    rerender();
    await waitFor(() => expect(get).toHaveBeenCalledTimes(3));
    expect(result.current.data).toBeUndefined();
    expect(result.current.loading).toBe(true);
    expect(result.current.refreshing).toBe(false);
    await act(async () => {
      second.resolve({ value: 'two' });
      back.resolve({ value: 'one again' });
    });
    expect(result.current.data?.value).toBe('one again');
  });
});
