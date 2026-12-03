/** A passive POST keeps private search out of URLs without becoming a mutation. */
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useApiQuery } from '../useApiQuery';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
afterEach(() => vi.unstubAllGlobals());

describe('passive POST reads', () => {
  it('sends a private body with cookies, rereads it, and discards a late previous search', async () => {
    const old = Promise.withResolvers<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockReturnValueOnce(old.promise)
      .mockImplementation(() => Promise.resolve(Response.json({ title: 'Current result' })));
    vi.stubGlobal('fetch', fetch);
    const { result, rerender, unmount } = renderHook(
      ({ search }) =>
        useApiQuery<{ title: string }>('/news/query', {
          componentName: 'News',
          read: { method: 'POST', body: { search } },
        }),
      { initialProps: { search: 'private former query' } }
    );
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    const [url, first] = fetch.mock.calls[0];
    expect(String(url)).not.toContain('private');
    expect(first?.method).toBe('POST');
    expect(first?.body).toBe(JSON.stringify({ search: 'private former query' }));
    expect(first?.credentials).toBe('include');
    rerender({ search: 'private new query' });
    await waitFor(() => expect(result.current.data?.title).toBe('Current result'));
    expect(first?.signal?.aborted).toBe(true);
    await act(async () => old.resolve(Response.json({ title: 'Obsolete result' })));
    expect(result.current.data?.title).toBe('Current result');
    await act(async () => result.current.refetch());
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(result.current.error).toBeNull();
    expect(fetch.mock.lastCall?.[1]?.body).toBe(JSON.stringify({ search: 'private new query' }));
    unmount();
  });

  it('does not send a disabled read and does not reread equal JSON bodies', async () => {
    const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json([]));
    vi.stubGlobal('fetch', fetch);
    const { rerender } = renderHook(
      ({ enabled }) =>
        useApiQuery('/news/query', {
          componentName: 'News',
          enabled,
          read: { method: 'POST', body: { search: 'same' } },
        }),
      { initialProps: { enabled: false } }
    );
    expect(fetch).not.toHaveBeenCalled();
    rerender({ enabled: true });
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    rerender({ enabled: true });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
