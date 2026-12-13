/**
 * useMemorySearch — the search over every memory on the memory screen (owner request 2026-12-12).
 *
 * Read through the REAL read door, the transport alone faked: no words, nothing is asked;
 * the words are asked once for every part; a part is paged further on its own route by
 * the offset of what it already shows, never past its exact total; a further page that
 * fails is said and kept trying; the parts of the words before never show under new ones.
 */

import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ExchangeItem } from '@/lib/memories/exchange-history';

const { useAuth, get } = vi.hoisted(() => ({
  useAuth: vi.fn(),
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

import { useMemorySearch } from '../useMemorySearch';

function memory(id: string, pinned = false) {
  return {
    id,
    content: `memory ${id}`,
    category: 'event' as const,
    emotional_weight: 0,
    trigger_topic: '',
    usage_nuance: '',
    importance: 0.7,
    created_at: '2026-12-01T09:00:00Z',
    updated_at: null,
    pinned,
    usage_count: 0,
    last_accessed_at: null,
    fades_at: null,
  };
}

function exchange(id: string): ExchangeItem {
  return {
    id,
    author: 'person',
    written_at: '2026-12-01T09:00:00Z',
    words: `words ${id}`,
    cut_before: false,
    cut_after: false,
    automated: false,
  };
}

/** What the server answers for a search, the parts named by their ids. */
function answer(
  query: string,
  parts: { passing?: string[]; passingTotal?: number; exchanges?: string[] } = {}
): unknown {
  const passing = parts.passing ?? [];
  const exchanges = parts.exchanges ?? [];
  return {
    query,
    directives: { items: [], total: 0 },
    lasting: { items: [], total: 0 },
    passing: { items: passing.map(id => memory(id)), total: parts.passingTotal ?? passing.length },
    exchanges: { items: exchanges.map(exchange), total: exchanges.length },
    journal: { items: [], total: 0 },
  };
}

function asked(): Array<[string, unknown]> {
  return get.mock.calls.map(([endpoint, config]) => [endpoint, config?.params]);
}

function ids(result: { current: ReturnType<typeof useMemorySearch> }, part: 'passing') {
  return result.current.found?.[part].items.map(item => item.id) ?? [];
}

function mount(words = '', revision: string | number = 0) {
  return renderHook(
    ({ words: typed, revision: stamp }: { words: string; revision: string | number }) =>
      useMemorySearch(typed, stamp),
    { initialProps: { words, revision } }
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  useAuth.mockReturnValue({ user: { id: 'owner' } });
});

describe('useMemorySearch — what it asks', () => {
  it('asks nothing while no words are searched', async () => {
    const { result } = mount('');
    await act(async () => undefined);
    expect(get).not.toHaveBeenCalled();
    expect(result.current.found).toBeUndefined();
    expect(result.current.loading).toBe(false);
  });

  it('asks every part at once for the words', async () => {
    get.mockResolvedValueOnce(answer('vélo', { passing: ['m1'], exchanges: ['e1'] }));
    const { result } = mount('vélo');
    await waitFor(() => expect(ids(result, 'passing')).toEqual(['m1']));
    expect(asked()).toEqual([['/memories/search', { q: 'vélo' }]]);
    expect(result.current.found?.exchanges.total).toBe(1);
  });

  it('never shows the parts of the words before under new ones', async () => {
    get.mockResolvedValueOnce(answer('vélo', { passing: ['m1'] }));
    const { result, rerender } = mount('vélo');
    await waitFor(() => expect(ids(result, 'passing')).toEqual(['m1']));

    const pending = Promise.withResolvers<unknown>();
    get.mockReturnValueOnce(pending.promise);
    rerender({ words: 'course', revision: 0 });
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    expect(result.current.found).toBeUndefined();
    await act(async () => pending.resolve(answer('course', { passing: ['m2'] })));
    expect(ids(result, 'passing')).toEqual(['m2']);
  });

  it('reads the same words again in place when what it searches changed', async () => {
    get.mockResolvedValueOnce(answer('vélo', { passing: ['m1'] }));
    const { result, rerender } = mount('vélo', 0);
    await waitFor(() => expect(ids(result, 'passing')).toEqual(['m1']));

    get.mockResolvedValueOnce(answer('vélo', { passing: ['m1', 'm3'] }));
    rerender({ words: 'vélo', revision: 1 });
    await waitFor(() => expect(ids(result, 'passing')).toEqual(['m1', 'm3']));
    expect(get).toHaveBeenCalledTimes(2);
  });
});

describe('useMemorySearch — a part paged further', () => {
  it('reads the next page of one part by the offset of what it shows, up to its total', async () => {
    get.mockResolvedValueOnce(answer('vélo', { passing: ['m1', 'm2'], passingTotal: 3 }));
    const { result } = mount('vélo');
    await waitFor(() => expect(ids(result, 'passing')).toEqual(['m1', 'm2']));
    expect(result.current.hasMore('passing')).toBe(true);
    expect(result.current.hasMore('exchanges')).toBe(false);

    get.mockResolvedValueOnce({ items: [memory('m3')], total: 3 });
    await act(() => result.current.loadMore('passing'));

    expect(asked()[1]).toEqual(['/memories/search/passing', { q: 'vélo', offset: 2 }]);
    expect(ids(result, 'passing')).toEqual(['m1', 'm2', 'm3']);
    expect(result.current.hasMore('passing')).toBe(false);
  });

  it('says a further page that failed, keeps the rows, and reads it again on demand', async () => {
    get.mockResolvedValueOnce(answer('vélo', { passing: ['m1'], passingTotal: 2 }));
    const { result } = mount('vélo');
    await waitFor(() => expect(ids(result, 'passing')).toEqual(['m1']));

    get.mockRejectedValueOnce(new Error('offline'));
    await act(() => result.current.loadMore('passing'));
    expect(result.current.moreFailed('passing')).toBe(true);
    expect(ids(result, 'passing')).toEqual(['m1']);

    get.mockResolvedValueOnce({ items: [memory('m2')], total: 2 });
    await act(() => result.current.loadMore('passing'));
    expect(result.current.moreFailed('passing')).toBe(false);
    expect(ids(result, 'passing')).toEqual(['m1', 'm2']);
  });

  it('forgets the further pages of a search read again', async () => {
    get.mockResolvedValueOnce(answer('vélo', { passing: ['m1'], passingTotal: 2 }));
    const { result, rerender } = mount('vélo', 0);
    await waitFor(() => expect(ids(result, 'passing')).toEqual(['m1']));
    get.mockResolvedValueOnce({ items: [memory('m2')], total: 2 });
    await act(() => result.current.loadMore('passing'));
    expect(ids(result, 'passing')).toEqual(['m1', 'm2']);

    get.mockResolvedValueOnce(answer('vélo', { passing: ['m1'], passingTotal: 1 }));
    rerender({ words: 'vélo', revision: 1 });
    await waitFor(() => expect(result.current.found?.passing.total).toBe(1));
    expect(ids(result, 'passing')).toEqual(['m1']);
  });
});

describe('useMemorySearch — the answer refused', () => {
  it('withdraws nothing it never showed and says the failure', async () => {
    get.mockRejectedValueOnce(new Error('offline'));
    const { result } = mount('vélo');
    await waitFor(() => expect(result.current.failed).toBe(true));
    expect(result.current.found).toBeUndefined();

    get.mockResolvedValueOnce(answer('vélo', { passing: ['m1'] }));
    act(() => result.current.retry());
    await waitFor(() => expect(ids(result, 'passing')).toEqual(['m1']));
    expect(result.current.failed).toBe(false);
  });
});
