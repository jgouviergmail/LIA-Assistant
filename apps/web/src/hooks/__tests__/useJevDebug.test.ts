import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import apiClient from '@/lib/api-client';
import { useJevDebug } from '../useJevDebug';

/** The discussion the panel shows: its JEV view is the only one read. */
const SCOPE = {
  conversation_id: '00000000-0000-4000-8000-000000000002',
  conversation_revision: 1,
};

beforeEach(() => {
  vi.restoreAllMocks();
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('temporary JEV feed polling', () => {
  it('starts neither a read nor a timer until the panel owner enables observation', async () => {
    const get = vi
      .spyOn(apiClient, 'get')
      .mockResolvedValue({ calls: [], limit: 30, retention_seconds: 3600 });
    const { rerender, unmount } = renderHook(({ enabled }) => useJevDebug(SCOPE, enabled), {
      initialProps: { enabled: false },
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15000);
    });
    expect(get).not.toHaveBeenCalled();
    rerender({ enabled: true });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(get).toHaveBeenCalledTimes(1);
    // The read names the discussion: no other discussion's calls can answer it.
    expect(get.mock.calls[0][0]).toBe('/debug/jev');
    expect(get.mock.calls[0][1]).toEqual(expect.objectContaining({ params: SCOPE }));
    rerender({ enabled: false });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15000);
    });
    expect(get).toHaveBeenCalledTimes(1);
    unmount();
  });
  it('polls only a visible idle view, aborts pending requests on unmount, and stops its timer', async () => {
    const visible = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
    const get = vi
      .spyOn(apiClient, 'get')
      .mockResolvedValue({ calls: [], limit: 30, retention_seconds: 3600 });
    const { result, unmount } = renderHook(() => useJevDebug(SCOPE));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(get).toHaveBeenCalledTimes(1);
    expect(result.current.data?.calls).toEqual([]);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(get).toHaveBeenCalledTimes(2);
    visible.mockReturnValue('hidden');
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });
    expect(get).toHaveBeenCalledTimes(2);
    visible.mockReturnValue('visible');
    get.mockReturnValue(new Promise(() => {}));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(get).toHaveBeenCalledTimes(3);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });
    expect(get).toHaveBeenCalledTimes(3);
    const signal = get.mock.calls[2][1]?.signal;
    unmount();
    expect(signal?.aborted).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });
    expect(get).toHaveBeenCalledTimes(3);
  });
});
