/**
 * useExchangeList — the list of the exchange history on the memory screen (ADR-416).
 *
 * Read through the REAL read door, the transport alone faked: what this hook adds is
 * decided by how that door behaves between two requests. The door keeps an answer on
 * hand until another lands, so a search that fails would otherwise leave the rows of
 * the search before on screen under the new words.
 */

import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ExchangeItem, ExchangeList } from '@/lib/memories/exchange-history';

const { useAuth, get } = vi.hoisted(() => ({
  useAuth: vi.fn(),
  // The transport's own signature, so what it was asked reads typed.
  get: vi.fn<(endpoint: string, config?: { params?: unknown }) => Promise<unknown>>(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { get } };
});
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

import { AnswerRefused } from '@/lib/server-answer';

import { useExchangeList } from '../useExchangeList';

const HISTORY = '/exchange-history';

function exchange(id: string, over: Partial<ExchangeItem> = {}): ExchangeItem {
  return {
    id,
    author: 'person',
    written_at: '2026-12-01T09:00:00Z',
    words: `words of ${id}`,
    cut_before: false,
    cut_after: false,
    automated: false,
    ...over,
  };
}

function page(ids: string[], next: string | null = null): ExchangeList {
  return { items: ids.map(id => exchange(id)), has_more: next !== null, next_cursor: next };
}

/** What the transport was asked: the route and its query, without the signal. */
function asked(): Array<[string, unknown]> {
  return get.mock.calls.map(([endpoint, config]) => [endpoint, config?.params]);
}

function listed(result: { current: ReturnType<typeof useExchangeList> }): string[] {
  return result.current.items.map(item => item.id);
}

function mount(search = '', revision: string | number = 0) {
  return renderHook(
    ({ search: words, revision: stamp }: { search: string; revision: string | number }) =>
      useExchangeList(words, stamp),
    { initialProps: { search, revision } }
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  useAuth.mockReturnValue({ user: { id: 'owner' } });
});

describe('useExchangeList — pages', () => {
  it('lists the first page, then continues it by the cursor the API gave', async () => {
    get.mockResolvedValueOnce(page(['c', 'b'], 'after-b'));
    const { result } = mount();

    await waitFor(() => expect(listed(result)).toEqual(['c', 'b']));
    expect(result.current.hasMore).toBe(true);
    expect(asked()).toEqual([[HISTORY, undefined]]);

    get.mockResolvedValueOnce(page(['a']));
    await act(() => result.current.loadMore());

    expect(listed(result)).toEqual(['c', 'b', 'a']);
    expect(result.current.hasMore).toBe(false);
    expect(asked()[1]).toEqual([HISTORY, { cursor: 'after-b' }]);
  });

  it('says a following page that failed, keeps the rows, and reads it again on demand', async () => {
    get.mockResolvedValueOnce(page(['b'], 'after-b'));
    const { result } = mount();
    await waitFor(() => expect(listed(result)).toEqual(['b']));

    get.mockRejectedValueOnce(new Error('offline'));
    await act(() => result.current.loadMore());

    expect(result.current.moreFailed).toBe(true);
    expect(listed(result)).toEqual(['b']);
    expect(result.current.hasMore).toBe(true);

    get.mockResolvedValueOnce(page(['a']));
    await act(() => result.current.loadMore());

    expect(result.current.moreFailed).toBe(false);
    expect(listed(result)).toEqual(['b', 'a']);
  });

  it('refuses a second read of the same following page while one is on its way', async () => {
    get.mockResolvedValueOnce(page(['b'], 'after-b'));
    const { result } = mount();
    await waitFor(() => expect(listed(result)).toEqual(['b']));

    const pending = Promise.withResolvers<ExchangeList>();
    get.mockReturnValueOnce(pending.promise);
    act(() => void result.current.loadMore());
    await waitFor(() => expect(result.current.loadingMore).toBe(true));
    await act(() => result.current.loadMore());
    await act(async () => pending.resolve(page(['a'])));

    expect(get).toHaveBeenCalledTimes(2);
    expect(listed(result)).toEqual(['b', 'a']);
  });
});

describe('useExchangeList — a search', () => {
  it('asks for the words, and never shows the rows of the search before under them', async () => {
    get.mockResolvedValueOnce(page(['everything']));
    const { result, rerender } = mount();
    await waitFor(() => expect(listed(result)).toEqual(['everything']));

    const pending = Promise.withResolvers<ExchangeList>();
    get.mockReturnValueOnce(pending.promise);
    rerender({ search: 'lantern', revision: 0 });

    // The read is on its way: nothing of the list before stands under the new words.
    expect(listed(result)).toEqual([]);
    expect(result.current.loading).toBe(true);
    await act(async () => pending.resolve(page(['found'])));

    expect(listed(result)).toEqual(['found']);
    expect(asked()[1]).toEqual([HISTORY, { q: 'lantern' }]);
  });

  it('says a search that failed, and shows nothing of the search before', async () => {
    get.mockResolvedValueOnce(page(['everything']));
    const { result, rerender } = mount();
    await waitFor(() => expect(listed(result)).toEqual(['everything']));

    get.mockRejectedValueOnce(new Error('offline'));
    rerender({ search: 'lantern', revision: 0 });

    await waitFor(() => expect(result.current.failed).toBe(true));
    expect(listed(result)).toEqual([]);
    expect(result.current.hasMore).toBe(false);

    // The retry reads the search on screen, not the one that last answered.
    get.mockResolvedValueOnce(page(['found']));
    act(() => result.current.retry());

    await waitFor(() => expect(listed(result)).toEqual(['found']));
    expect(result.current.failed).toBe(false);
    expect(asked()[2]).toEqual([HISTORY, { q: 'lantern' }]);
  });

  it('continues a search with its own words', async () => {
    get.mockResolvedValueOnce(page(['b'], 'after-b'));
    const { result } = mount('lantern');
    await waitFor(() => expect(listed(result)).toEqual(['b']));

    get.mockResolvedValueOnce(page(['a']));
    await act(() => result.current.loadMore());

    expect(asked()[1]).toEqual([HISTORY, { q: 'lantern', cursor: 'after-b' }]);
  });

  it('drops a following page that lands after another search took its place', async () => {
    get.mockResolvedValueOnce(page(['b'], 'after-b'));
    const { result, rerender } = mount();
    await waitFor(() => expect(listed(result)).toEqual(['b']));

    const late = Promise.withResolvers<ExchangeList>();
    get.mockReturnValueOnce(late.promise);
    act(() => void result.current.loadMore());
    get.mockResolvedValueOnce(page(['found']));
    rerender({ search: 'lantern', revision: 0 });
    await waitFor(() => expect(listed(result)).toEqual(['found']));

    await act(async () => late.resolve(page(['a'])));

    expect(listed(result)).toEqual(['found']);
    expect(result.current.loadingMore).toBe(false);
  });
});

describe('useExchangeList — the history changed', () => {
  it('reads the same list again in place, and starts over from its first page', async () => {
    get.mockResolvedValueOnce(page(['c', 'b'], 'after-b'));
    const { result, rerender } = mount('', 2);
    await waitFor(() => expect(listed(result)).toEqual(['c', 'b']));
    get.mockResolvedValueOnce(page(['a']));
    await act(() => result.current.loadMore());
    expect(listed(result)).toEqual(['c', 'b', 'a']);

    const pending = Promise.withResolvers<ExchangeList>();
    get.mockReturnValueOnce(pending.promise);
    rerender({ search: '', revision: 0 });

    // The rows stay while the list is read again: a refresh, never a first load.
    await waitFor(() => expect(result.current.refreshing).toBe(true));
    expect(result.current.loading).toBe(false);
    expect(listed(result)).toEqual(['c', 'b', 'a']);
    await act(async () => pending.resolve(page([])));

    expect(listed(result)).toEqual([]);
    expect(result.current.hasMore).toBe(false);
  });

  it('withdraws the list when that read fails: what it showed may be gone', async () => {
    get.mockResolvedValueOnce(page(['c']));
    const { result, rerender } = mount('', 1);
    await waitFor(() => expect(listed(result)).toEqual(['c']));

    get.mockRejectedValueOnce(new Error('offline'));
    rerender({ search: '', revision: 0 });

    await waitFor(() => expect(result.current.failed).toBe(true));
    expect(listed(result)).toEqual([]);
  });
});

describe('useExchangeList — an answer the page cannot read', () => {
  it('holds a list its schema refuses as a failed read', async () => {
    get.mockResolvedValueOnce({ ...page([]), items: [{ ...exchange('a'), author: 'someone' }] });
    const { result } = mount();

    await waitFor(() => expect(result.current.failed).toBe(true));
    expect(listed(result)).toEqual([]);
  });

  it('reads one exchange whole by its own route, through its schema', async () => {
    get.mockResolvedValueOnce(page(['a']));
    const { result } = mount();
    await waitFor(() => expect(listed(result)).toEqual(['a']));

    get.mockResolvedValueOnce(exchange('a', { words: 'every word of it' }));
    const whole = await result.current.readWhole('a');

    expect(whole.words).toBe('every word of it');
    expect(asked()[1]).toEqual([`${HISTORY}/a`, undefined]);

    get.mockResolvedValueOnce({ ...exchange('a'), words: 12 });
    await expect(result.current.readWhole('a')).rejects.toBeInstanceOf(AnswerRefused);
  });
});
