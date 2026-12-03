import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useNewsJob } from '../useNewsJob';
import { NEWS_JOB_POLL_MS, NEWS_JOB_POLL_LIMIT } from '@/lib/constants';
import type { NewsJob } from '@/types/news';

vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner' } }) }));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
const job: NewsJob = {
  replaces_job_id: null,
  job_id: 'job',
  state: 'running',
  call_ids: ['call'],
  reserved_eur: '0.04',
  usage: {
    reported_eur: '0',
    billed_eur: '0',
    input_tokens: 0,
    output_tokens: 0,
    cache_read_tokens: 0,
    cache_write_tokens: 0,
    final: false,
  },
};
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
describe('owned News job observation', () => {
  it('resumes observation after returning from a hidden tab without sending another act', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async () => Response.json(job));
    vi.stubGlobal('fetch', fetch);
    let visibility: DocumentVisibilityState = 'visible';
    const state = vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility);
    const { result } = renderHook(() => useNewsJob('job'));
    await waitFor(() => expect(result.current.data?.state).toBe('running'));
    vi.useFakeTimers();
    await act(async () => {
      await result.current.check();
    });
    const before = fetch.mock.calls.length;
    await act(async () => {
      visibility = 'hidden';
      document.dispatchEvent(new Event('visibilitychange'));
      await vi.advanceTimersByTimeAsync(NEWS_JOB_POLL_MS * 2);
    });
    expect(fetch).toHaveBeenCalledTimes(before);
    await act(async () => {
      visibility = 'visible';
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(NEWS_JOB_POLL_MS);
    });
    expect(fetch).toHaveBeenCalledTimes(before + 1);
    state.mockRestore();
  });
  it('continues bounded observation when generation finished before publication', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(() => Promise.resolve(Response.json({ ...job, state: 'succeeded' })));
    vi.stubGlobal('fetch', fetch);
    const { result, rerender } = renderHook(({ pending }) => useNewsJob('job', pending), {
      initialProps: { pending: true },
    });
    await waitFor(() => expect(result.current.data?.state).toBe('succeeded'));
    vi.useFakeTimers();
    await act(async () => {
      await result.current.check();
    });
    const before = fetch.mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(NEWS_JOB_POLL_MS);
    });
    expect(fetch).toHaveBeenCalledTimes(before + 1);
    rerender({ pending: false });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(NEWS_JOB_POLL_MS * 3);
    });
    expect(fetch).toHaveBeenCalledTimes(before + 1);
  });
  it('only reads, bounds polling, and stops on unmount', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(() => Promise.resolve(Response.json(job)));
    vi.stubGlobal('fetch', fetch);
    const { result, unmount } = renderHook(() => useNewsJob('job'));
    await waitFor(() => expect(result.current.data?.state).toBe('running'));
    vi.useFakeTimers();
    // Re-arm through the explicit check so the test clock owns the next timer.
    await act(async () => {
      await result.current.check();
    });
    for (let index = 0; index <= NEWS_JOB_POLL_LIMIT; index++) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(NEWS_JOB_POLL_MS);
      });
    }
    expect(result.current.paused).toBe(true);
    expect(fetch.mock.calls.length).toBeLessThanOrEqual(NEWS_JOB_POLL_LIMIT + 2);
    expect(
      fetch.mock.calls.every(([, options]) => !options?.method || options.method === 'GET')
    ).toBe(true);
    const count = fetch.mock.calls.length;
    unmount();
    await vi.advanceTimersByTimeAsync(NEWS_JOB_POLL_MS * 10);
    expect(fetch).toHaveBeenCalledTimes(count);
  });
  it('never retries an uncertain generation and cancels an outstanding read', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(() => Promise.resolve(Response.json({ ...job, state: 'uncertain' })));
    vi.stubGlobal('fetch', fetch);
    const { result, unmount } = renderHook(() => useNewsJob('job'));
    await waitFor(() => expect(result.current.data?.state).toBe('uncertain'));
    vi.useFakeTimers();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(NEWS_JOB_POLL_MS * 3);
    });
    expect(fetch).toHaveBeenCalledTimes(1);
    unmount();
    expect(fetch.mock.calls[0][1]?.signal?.aborted).toBe(true);
  });
});
