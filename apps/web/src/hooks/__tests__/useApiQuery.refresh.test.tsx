/**
 * A refresh is not a first load (owner rules 2026-10-21 and 2026-11-26).
 *
 * `loading` says the current request has no answer yet; a re-read of an
 * answered request is `refreshing`, its answer kept on screen, so a screen
 * gating its content on `loading` never swaps it for a placeholder.
 */
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useApiQuery } from '../useApiQuery';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

afterEach(() => vi.unstubAllGlobals());

function reply(data: unknown): Response {
  return Response.json(data);
}

describe('useApiQuery refresh semantics', () => {
  it('re-reads an answered request as a refresh, the answer kept on screen', async () => {
    const held = Promise.withResolvers<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(reply('first'))
      .mockReturnValueOnce(held.promise);
    vi.stubGlobal('fetch', fetch);
    const { result } = renderHook(() => useApiQuery<string>('/proof', { componentName: 'Proof' }));
    expect(result.current.loading).toBe(true);
    expect(result.current.refreshing).toBe(false);
    await waitFor(() => expect(result.current.data).toBe('first'));
    expect(result.current.loading).toBe(false);

    let reread!: Promise<void>;
    act(() => {
      reread = result.current.refetch();
    });
    expect(result.current.loading).toBe(false);
    expect(result.current.refreshing).toBe(true);
    expect(result.current.data).toBe('first');

    await act(async () => {
      held.resolve(reply('second'));
      await reread;
    });
    expect(result.current.data).toBe('second');
    expect(result.current.refreshing).toBe(false);
    expect(result.current.loading).toBe(false);
  });

  it('keeps the answer and states the error when a refresh fails', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(reply('kept'))
      .mockRejectedValueOnce(new Error('offline'));
    vi.stubGlobal('fetch', fetch);
    const { result } = renderHook(() => useApiQuery<string>('/proof', { componentName: 'Proof' }));
    await waitFor(() => expect(result.current.data).toBe('kept'));
    await act(async () => result.current.refetch());
    expect(result.current.data).toBe('kept');
    expect(result.current.error?.message).toBe('offline');
    expect(result.current.loading).toBe(false);
    expect(result.current.refreshing).toBe(false);
  });

  it('reads a new endpoint or new deps as a first load', async () => {
    const fresh = Promise.withResolvers<Response>();
    const other = Promise.withResolvers<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(reply('a'))
      .mockReturnValueOnce(fresh.promise)
      .mockReturnValueOnce(other.promise);
    vi.stubGlobal('fetch', fetch);
    const { result, rerender } = renderHook(
      ({ endpoint, owner }) =>
        useApiQuery<string>(endpoint, { componentName: 'Proof', deps: [owner] }),
      { initialProps: { endpoint: '/a', owner: 'one' } }
    );
    await waitFor(() => expect(result.current.data).toBe('a'));
    rerender({ endpoint: '/b', owner: 'one' });
    // From the very render that changed the request: `data` is still /a's answer.
    expect(result.current.data).toBe('a');
    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(result.current.loading).toBe(true);
    expect(result.current.refreshing).toBe(false);
    await act(async () => fresh.resolve(reply('b')));
    expect(result.current.loading).toBe(false);

    rerender({ endpoint: '/b', owner: 'two' });
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));
    expect(result.current.loading).toBe(true);
    await act(async () => other.resolve(reply('b for two')));
    expect(result.current.data).toBe('b for two');
  });

  it('re-reads in place when a refreshOn value changes, once, and never at mount', async () => {
    const held = Promise.withResolvers<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(reply('rev 1'))
      .mockReturnValueOnce(held.promise);
    vi.stubGlobal('fetch', fetch);
    const { result, rerender } = renderHook(
      ({ revision }) =>
        useApiQuery<string>('/proof', { componentName: 'Proof', refreshOn: [revision] }),
      { initialProps: { revision: 1 }, reactStrictMode: true }
    );
    await waitFor(() => expect(result.current.data).toBe('rev 1'));
    expect(fetch).toHaveBeenCalledTimes(1);

    rerender({ revision: 2 });
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(result.current.refreshing).toBe(true);
    expect(result.current.loading).toBe(false);
    expect(result.current.data).toBe('rev 1');
    await act(async () => held.resolve(reply('rev 2')));
    expect(result.current.data).toBe('rev 2');
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('reads a new request once when its deps and a refreshOn value change together', async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(reply('one'))
      .mockResolvedValueOnce(reply('two'));
    vi.stubGlobal('fetch', fetch);
    const { result, rerender } = renderHook(
      ({ owner, revision }) =>
        useApiQuery<string>('/proof', {
          componentName: 'Proof',
          deps: [owner],
          refreshOn: [revision],
        }),
      { initialProps: { owner: 'one', revision: 1 } }
    );
    await waitFor(() => expect(result.current.data).toBe('one'));
    rerender({ owner: 'two', revision: 2 });
    await waitFor(() => expect(result.current.data).toBe('two'));
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('reads once when a query is enabled by the very change of its refreshOn value', async () => {
    // A resource's first invalidation both enables the read and moves its revision.
    const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(reply('counted'));
    vi.stubGlobal('fetch', fetch);
    const { result, rerender } = renderHook(
      ({ revision }) =>
        useApiQuery<string>('/proof', {
          componentName: 'Proof',
          enabled: revision > 0,
          refreshOn: [revision],
        }),
      { initialProps: { revision: 0 } }
    );
    await act(async () => {});
    expect(fetch).not.toHaveBeenCalled();

    rerender({ revision: 1 });
    await waitFor(() => expect(result.current.data).toBe('counted'));
    await act(async () => {});
    expect(fetch).toHaveBeenCalledTimes(1);

    rerender({ revision: 2 });
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  });

  it('counts an accepted server answer as the answer of the current request', async () => {
    const held = Promise.withResolvers<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockRejectedValueOnce(new Error('offline'))
      .mockReturnValueOnce(held.promise);
    vi.stubGlobal('fetch', fetch);
    const { result } = renderHook(() => useApiQuery<string>('/proof', { componentName: 'Proof' }));
    await waitFor(() => expect(result.current.error).not.toBeNull());
    act(() => {
      result.current.acceptData('accepted');
    });
    let reread!: Promise<void>;
    act(() => {
      reread = result.current.refetch();
    });
    expect(result.current.refreshing).toBe(true);
    expect(result.current.loading).toBe(false);
    await act(async () => {
      held.resolve(reply('read'));
      await reread;
    });
    expect(result.current.data).toBe('read');
  });

  it('keeps a failure said while its retry runs, and clears it when the retry lands', async () => {
    const held = Promise.withResolvers<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockRejectedValueOnce(new Error('offline'))
      .mockReturnValueOnce(held.promise);
    vi.stubGlobal('fetch', fetch);
    const { result } = renderHook(() => useApiQuery<string>('/proof', { componentName: 'Proof' }));
    await waitFor(() => expect(result.current.error?.message).toBe('offline'));

    let retry!: Promise<void>;
    act(() => {
      retry = result.current.refetch();
    });
    // The alert holding the focused retry stays: nothing new is known yet.
    expect(result.current.error?.message).toBe('offline');
    expect(result.current.loading).toBe(false);
    expect(result.current.refreshing).toBe(true);

    await act(async () => {
      held.resolve(reply('back'));
      await retry;
    });
    expect(result.current.error).toBeNull();
    expect(result.current.data).toBe('back');
    expect(result.current.refreshing).toBe(false);
  });

  it('keeps a failure said through a poll that fails again', async () => {
    const poll = Promise.withResolvers<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockRejectedValueOnce(new Error('first'))
      .mockReturnValueOnce(poll.promise);
    vi.stubGlobal('fetch', fetch);
    const { result } = renderHook(() => useApiQuery<string>('/proof', { componentName: 'Proof' }));
    await waitFor(() => expect(result.current.error?.message).toBe('first'));

    let polled!: Promise<void>;
    act(() => {
      polled = result.current.refetch();
    });
    // While the poll reads, the failure stays said: nothing on screen changes.
    expect(result.current.error?.message).toBe('first');
    expect(result.current.refreshing).toBe(true);
    expect(result.current.loading).toBe(false);

    await act(async () => {
      poll.reject(new Error('second'));
      await polled;
    });
    expect(result.current.error?.message).toBe('second');
    expect(result.current.refreshing).toBe(false);
  });

  it("never shows another request's failure", async () => {
    const fresh = Promise.withResolvers<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockRejectedValueOnce(new Error('a is down'))
      .mockReturnValueOnce(fresh.promise);
    vi.stubGlobal('fetch', fetch);
    const { result, rerender } = renderHook(
      ({ endpoint }) => useApiQuery<string>(endpoint, { componentName: 'Proof' }),
      { initialProps: { endpoint: '/a' } }
    );
    await waitFor(() => expect(result.current.error?.message).toBe('a is down'));
    rerender({ endpoint: '/b' });
    expect(result.current.error).toBeNull();
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(result.current.loading).toBe(true);
    await act(async () => fresh.resolve(reply('b')));
    expect(result.current.data).toBe('b');
  });

  it('never counts a local setData as an answer', async () => {
    const held = Promise.withResolvers<Response>();
    vi.stubGlobal('fetch', vi.fn<typeof globalThis.fetch>().mockReturnValueOnce(held.promise));
    const { result } = renderHook(() => useApiQuery<string>('/proof', { componentName: 'Proof' }));
    await waitFor(() => expect(result.current.loading).toBe(true));
    act(() => result.current.setData('local'));
    expect(result.current.data).toBe('local');
    expect(result.current.loading).toBe(true);
    expect(result.current.refreshing).toBe(false);
    await act(async () => held.resolve(reply('server')));
    expect(result.current.data).toBe('server');
    expect(result.current.loading).toBe(false);
  });
});
