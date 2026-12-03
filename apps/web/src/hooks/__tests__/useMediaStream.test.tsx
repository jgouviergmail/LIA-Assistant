/** Real query lifetimes, monotonic expiry, visibility and terminal polling boundaries. */
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useMediaStream, useStreamTitleSearch } from '../useMediaStream';
import { useBoundedPolling } from '../useStreamRead';
import { PollLifetime } from '@/lib/media/stream-clock';
import type { StreamFilters, StreamRead } from '@/types/media-stream';
import { streamWork } from '@/components/media/__tests__/stream-fixtures';

const { get, post, locale } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  locale: { language: 'fr' },
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { ...original.default, get, post } };
});
vi.mock('react-i18next', () => ({ useTranslation: () => ({ i18n: locale }) }));

const filters: StreamFilters = {
  country: 'FR',
  view: 'all',
  kind: 'all',
  platform: null,
  genres: [],
  origin: null,
};
const page = { generation: null, origin_revision: null, offset: 0 };
const preparing = (overrides: Partial<StreamRead> = {}): StreamRead => ({
  origin_generation: null,
  platform_window: null,
  status: 'preparing',
  reason: null,
  page: null,
  server_now: '2026-12-01T10:00:00Z',
  retry_after_seconds: 2,
  poll_max_seconds: 6,
  ...overrides,
});

let visible = true;
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(performance, 'now').mockImplementation(() => Date.now());
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() =>
    visible ? 'visible' : 'hidden'
  );
  visible = true;
  locale.language = 'fr';
  get.mockReset();
  post.mockReset();
  get.mockResolvedValue(preparing());
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});
const advance = async (ms: number) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
};

describe('Stream read lifetimes', () => {
  it('retains the remaining visible allowance across closing and reopening a paid receipt', async () => {
    const retained = new PollLifetime();
    const revalidate = vi.fn(async () => undefined);
    const invalidate = vi.fn();
    const open = (identity: string) =>
      renderHook(() =>
        useBoundedPolling({
          identity,
          enabled: true,
          visible: true,
          timing: { freshUntil: null, waiting: true, maximum: 6, retry: 1 },
          busy: false,
          retained,
          revalidate,
          invalidate,
        })
      );
    const first = open('original-request');
    await advance(3000);
    first.unmount();
    const closedReads = revalidate.mock.calls.length;
    await advance(60000);
    expect(revalidate).toHaveBeenCalledTimes(closedReads);
    const reopened = open('original-request');
    await advance(2999);
    expect(reopened.result.current).toBe(false);
    await advance(1);
    expect(reopened.result.current).toBe(true);
    const reads = revalidate.mock.calls.length;
    await advance(60000);
    expect(revalidate).toHaveBeenCalledTimes(reads);
    reopened.unmount();
    const explicitNewRequest = open('new-request');
    await advance(5999);
    expect(explicitNewRequest.result.current).toBe(false);
    await advance(1);
    expect(explicitNewRequest.result.current).toBe(true);
    explicitNewRequest.unmount();
  });
  it('dates title-search offers at the earliest expiry without a second provider call', async () => {
    const work = streamWork();
    if (!work.availability) throw new Error('Offer fixture required');
    work.availability.expires_at = '2026-12-01T10:00:02Z';
    get.mockResolvedValue({
      server_now: '2026-12-01T10:00:00Z',
      state: { status: 'succeeded' },
      reason: null,
      poll_max_seconds: 6,
      retry_after_seconds: null,
      result: {
        works: [work],
        provider_totals: {},
        examined: 1,
        rejected: 0,
        truncated: false,
        offer_failures: [],
        failed_sources: [],
      },
    });
    const { result, unmount } = renderHook(() => useStreamTitleSearch());
    act(() => result.current.search('Title', 'FR', null));
    await advance(0);
    expect(result.current.fresh).toBe(true);
    await advance(2000);
    expect(result.current.fresh).toBe(false);
    expect(get).toHaveBeenCalledTimes(1);
    unmount();
  });
  it('does not show the previous country refresh refusal after changing country', async () => {
    get.mockResolvedValue(preparing({ status: 'ready' }));
    post.mockResolvedValue({
      state: null,
      reason: 'authority_unavailable',
      server_now: '2026-12-01T10:00:00Z',
    });
    const { result, rerender, unmount } = renderHook(
      ({ country }) => useMediaStream({ ...filters, country }, page),
      { initialProps: { country: 'FR' } }
    );
    await advance(0);
    await act(async () => result.current.verify());
    expect(result.current.refreshState?.reason).toBe('authority_unavailable');
    rerender({ country: 'IT' });
    await advance(0);
    expect(result.current.refreshState).toBeNull();
    unmount();
  });
  it('retries only the failed origin lookup on the generation the server named', async () => {
    get.mockResolvedValue(
      preparing({ status: 'deferred', reason: 'failed', origin_generation: 'held:1' })
    );
    post.mockResolvedValue({
      state: { status: 'queued' },
      server_now: '2026-12-01T10:00:00Z',
      reason: null,
    });
    const { result, unmount } = renderHook(() =>
      useMediaStream({ ...filters, origin: 'fr' }, page)
    );
    await advance(0);
    await act(async () => result.current.verify(true));
    expect(post.mock.calls[0][0]).toBe('/media/stream/refresh');
    expect(post.mock.calls[0][1]).toEqual({ country: 'FR', generation: 'held:1' });
    unmount();
  });
  it("reads a platform's catalogue page again as itself, never through the generation", async () => {
    const digest = 'a'.repeat(64);
    get.mockResolvedValue(
      preparing({ status: 'deferred', reason: 'failed', platform_window: digest })
    );
    post.mockResolvedValue({
      state: { status: 'queued' },
      server_now: '2026-12-01T10:00:00Z',
      reason: null,
    });
    const { result, unmount } = renderHook(() =>
      useMediaStream(
        { ...filters, platform: 'netflix' },
        { generation: 'platform', origin_revision: null, offset: 40 }
      )
    );
    await advance(0);
    await act(async () => result.current.verify(true));
    // The window the read named, and nothing of the generation beside it.
    expect(post.mock.calls[0][1]).toEqual({ country: 'FR', window: digest });
    unmount();
  });
  it('stops within the server visible budget and never posts from polling', async () => {
    const { result, unmount } = renderHook(() => useMediaStream(filters, page));
    await advance(0);
    expect(result.current.data?.status).toBe('preparing');
    await advance(6000);
    expect(result.current.pollingExhausted).toBe(true);
    const reads = get.mock.calls.length;
    await advance(60000);
    expect(get).toHaveBeenCalledTimes(reads);
    expect(post).not.toHaveBeenCalled();
    unmount();
  });

  it('suspends while hidden and resumes only the remaining visible allowance', async () => {
    const { result, unmount } = renderHook(() => useMediaStream(filters, page));
    await advance(0);
    await advance(3000);
    act(() => {
      visible = false;
      document.dispatchEvent(new Event('visibilitychange'));
    });
    const reads = get.mock.calls.length;
    await advance(60000);
    expect(get).toHaveBeenCalledTimes(reads);
    act(() => {
      visible = true;
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await advance(3000);
    expect(result.current.pollingExhausted).toBe(true);
    unmount();
  });

  it('dates a page at its original deadline, retaining content, and revalidates on return', async () => {
    get.mockResolvedValue(
      preparing({
        status: 'ready',
        retry_after_seconds: null,
        page: {
          generation: 'e:1',
          origin_revision: null,
          country: 'FR',
          language: 'fr',
          published_at: '2026-12-01T10:00:00Z',
          fresh_until: '2026-12-01T10:00:02Z',
          freshness: 'fresh',
          items: [],
          offset: 0,
          limit: 20,
          total: 0,
          origin_unread: 0,
          failed_sources: [],
          catalogue_exhaustive: false,
          set_aside: 0,
          catalogue_cut: false,
          rules: {
            recent_months: 18,
            best_min_votes: 200,
            gems_min_rating: 7.2,
            gems_min_votes: 20,
          },
        },
      })
    );
    const { result, unmount } = renderHook(() => useMediaStream(filters, page));
    await advance(0);
    expect(result.current.fresh).toBe(true);
    await advance(2000);
    expect(result.current.fresh).toBe(false);
    expect(result.current.data?.page?.generation).toBe('e:1');
    get.mockResolvedValue(preparing({ status: 'unavailable', reason: 'generation_expired' }));
    act(() => window.dispatchEvent(new Event('pageshow')));
    await advance(0);
    expect(get).toHaveBeenCalledTimes(2);
    expect(result.current.data?.reason).toBe('generation_expired');
    unmount();
  });

  it('ignores a delayed response for another country even when transport ignores abort', async () => {
    let answer: (value: StreamRead) => void = () => undefined;
    get.mockImplementationOnce(
      () =>
        new Promise<StreamRead>(resolve => {
          answer = resolve;
        })
    );
    const { result, rerender, unmount } = renderHook(
      ({ country }) => useMediaStream({ ...filters, country }, page),
      { initialProps: { country: 'FR' } }
    );
    await advance(0);
    get.mockResolvedValue(preparing({ status: 'unavailable', reason: 'country_unsupported' }));
    rerender({ country: 'CN' });
    await advance(0);
    await act(async () => answer(preparing()));
    expect(result.current.data?.reason).toBe('country_unsupported');
    unmount();
  });

  it('does not continue polling a deferred job or after unmount', async () => {
    get.mockResolvedValue(
      preparing({ status: 'deferred', reason: 'queue_full', retry_after_seconds: null })
    );
    const { unmount } = renderHook(() => useMediaStream(filters, page));
    await advance(0);
    await advance(20000);
    expect(get).toHaveBeenCalledTimes(1);
    unmount();
    await advance(20000);
    expect(get).toHaveBeenCalledTimes(1);
  });

  it('coalesces overlapping browser wake events into one read', async () => {
    get.mockResolvedValue(preparing({ status: 'ready' }));
    const { unmount } = renderHook(() => useMediaStream(filters, page));
    await advance(0);
    get.mockImplementationOnce(() => new Promise<StreamRead>(() => undefined));
    act(() => {
      window.dispatchEvent(new Event('focus'));
      window.dispatchEvent(new Event('pageshow'));
      window.dispatchEvent(new Event('online'));
    });
    await advance(0);
    expect(get).toHaveBeenCalledTimes(2);
    unmount();
  });

  it('keeps one search gesture across polls and retires it when the language changes', async () => {
    get.mockResolvedValue({
      server_now: '2026-12-01T10:00:00Z',
      result: null,
      reason: null,
      state: { status: 'queued', attempt: 'a', epoch: 'e', reason: null, updated: 1 },
      retry_after_seconds: 1,
      poll_max_seconds: 6,
    });
    const { result, rerender, unmount } = renderHook(() => useStreamTitleSearch());
    await advance(0);
    expect(get).not.toHaveBeenCalled();
    act(() => result.current.search(' A title ', 'IT', 'tv'));
    await advance(0);
    const first = get.mock.calls[0][1].params;
    expect(first).toMatchObject({
      q: 'A title',
      country: 'IT',
      kind: 'tv',
      request_id: expect.any(String),
    });
    await advance(2200);
    expect(get.mock.calls.length).toBeGreaterThan(1);
    for (const call of get.mock.calls) expect(call[1].params.request_id).toBe(first.request_id);
    locale.language = 'en';
    rerender();
    await advance(0);
    const count = get.mock.calls.length;
    expect(result.current.data).toBeUndefined();
    await advance(10000);
    expect(get).toHaveBeenCalledTimes(count);
    expect(result.current.requested).toBe(false);
    const identity = '910ae94f-09c5-4fad-90bf-992b8a1b5173';
    act(() => result.current.search('Another', 'FR', null, identity));
    await advance(0);
    expect(get.mock.calls.at(-1)?.[1].params.request_id).toBe(identity);
    act(() => result.current.clear());
    await advance(0);
    expect(result.current.data).toBeUndefined();
    expect(post).not.toHaveBeenCalled();
    unmount();
  });
});
