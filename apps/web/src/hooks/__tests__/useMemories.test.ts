/**
 * useMemories — the memory store behind the settings panel. As with the other
 * CRUD hooks, component tests mock it out, so its contract lives here: the
 * endpoint each operation targets and the **optimistic updaters**, whose
 * subtlety is that every one of them has to keep the `by_category` histogram
 * consistent with the items it just changed — a counter that drifts is a bug
 * nobody notices until the UI shows "3 preferences" above two rows.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { useEffect } from 'react';

import { renderHook, act } from '@/__tests__/test-utils';
import {
  dataQuery,
  mutateSpy,
  mutationResult,
  queryResult,
  setDataSpy,
  takeUpdater,
} from '@/__tests__/api-mocks';

const { useApiQuery } = vi.hoisted(() => ({ useApiQuery: vi.fn() }));
vi.mock('@/hooks/useApiQuery', () => ({ useApiQuery }));
const { useApiMutation } = vi.hoisted(() => ({ useApiMutation: vi.fn() }));
vi.mock('@/hooks/useApiMutation', () => ({ useApiMutation }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owned-memory-account' } }) }));

import { useMemories, getEmotionalEmoji } from '../useMemories';
import type { Memory, MemoryLimits, MemoryListResponse } from '@/hooks/useMemories';

const LIMITS: MemoryLimits = {
  content_min_chars: 3,
  content_max_chars: 500,
  trigger_topic_max_chars: 100,
  usage_nuance_max_chars: 300,
  import_max_memories: 500,
  import_max_file_kb: 2048,
};

function memory(over: Partial<Memory> = {}): Memory {
  return {
    id: 'm1',
    content: 'Prefers concise answers',
    category: 'preference',
    emotional_weight: 0.4,
    trigger_topic: 'style',
    usage_nuance: 'when answering',
    importance: 3,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    pinned: false,
    ...over,
  };
}

/** The five mutations, in the order the hook declares them. */
const mutate = {
  create: mutateSpy(),
  remove: mutateSpy(),
  update: mutateSpy(),
  removeAll: mutateSpy(),
  importFile: mutateSpy(),
};
const ORDER = [mutate.create, mutate.remove, mutate.update, mutate.removeAll, mutate.importFile];

const setData = setDataSpy<MemoryListResponse>();
const refetchVerified = vi.fn().mockResolvedValue(true);
/** What a re-read in place goes through (`useApplicationAccountQuery.refetch`). */
const refetchOutcome = vi.fn().mockResolvedValue('accepted');

function cache(over: Partial<MemoryListResponse> = {}): MemoryListResponse {
  return {
    items: [memory()],
    total: 1,
    by_category: { preference: 1 },
    limits: LIMITS,
    ...over,
  };
}

/** The memories query is the first `useApiQuery` call; categories the second. */
function setupWith(data: MemoryListResponse | undefined) {
  useApiQuery.mockImplementation(function useQueryFixture(
    endpoint: string,
    options: { onSuccess?: (value: unknown) => void }
  ) {
    const collection = endpoint !== '/memories/categories';
    const observedData = data;
    const notify = options.onSuccess;
    useEffect(() => {
      if (collection && observedData !== undefined) notify?.(observedData);
    }, [collection, observedData, notify]);
    return collection
      ? queryResult<MemoryListResponse>({ data, setData, refetchVerified, refetchOutcome })
      : dataQuery({ categories: [{ category: 'preference', count: 1, label: 'Préférences' }] });
  });
  return renderHook(() => useMemories());
}

const setup = (data: MemoryListResponse = cache()) => setupWith(data);

function applyUpdater(previous: MemoryListResponse | undefined) {
  return takeUpdater<MemoryListResponse>(setData)(previous);
}

beforeEach(() => {
  vi.clearAllMocks();
  let cursor = 0;
  useApiMutation.mockImplementation(() =>
    mutationResult({ mutate: ORDER[cursor++ % ORDER.length] })
  );
  Object.values(mutate).forEach(m => m.mockResolvedValue(undefined));
});

describe('getEmotionalEmoji', () => {
  it.each([
    [-9, '🔴'],
    [-7, '🔴'],
    [-5, '🟠'],
    [-3, '🟠'],
    [0, '⚪'],
    [2.9, '⚪'],
    [3, '🟢'],
    [6.9, '🟢'],
    [7, '💚'],
    [10, '💚'],
  ])('maps a weight of %s to %s', (weight, emoji) => {
    expect(getEmotionalEmoji(weight)).toBe(emoji);
  });
});

describe('useMemories — reading', () => {
  it('reads the collection and the category index', () => {
    const { result } = setup();

    expect(useApiQuery).toHaveBeenCalledWith('/memories', expect.objectContaining({}));
    expect(useApiQuery).toHaveBeenCalledWith('/memories/categories', expect.objectContaining({}));
    expect(result.current.memories).toHaveLength(1);
    expect(result.current.total).toBe(1);
    expect(result.current.byCategory).toEqual({ preference: 1 });
    expect(result.current.categories).toHaveLength(1);
  });

  it('falls back to empty collections on a missing payload', () => {
    const { result } = setupWith(undefined);

    expect(result.current.memories).toEqual([]);
    expect(result.current.total).toBe(0);
    expect(result.current.byCategory).toEqual({});
  });

  it('hands over the bounds the API published with the list', () => {
    const { result } = setup();

    expect(result.current.limits).toEqual(LIMITS);
  });

  it('knows no bound before the list answers', () => {
    const { result } = setupWith(undefined);

    expect(result.current.limits).toBeUndefined();
  });
});

describe('useMemories — creating', () => {
  const draft = { content: 'Likes espresso', category: 'preference' as const };

  it('prepends the new memory and recounts its category', async () => {
    const created = memory({ id: 'm2', content: 'Likes espresso' });
    mutate.create.mockResolvedValue(created);
    const { result } = setup();

    await act(async () => {
      await result.current.createMemory(draft);
    });

    expect(mutate.create).toHaveBeenCalledWith('/memories', draft);
    const next = applyUpdater(cache());
    expect(next?.items.map(m => m.id)).toEqual(['m2', 'm1']);
    expect(next?.total).toBe(2);
    expect(next?.by_category).toEqual({ preference: 2 });
  });

  it('writes nothing when the creation is refused', async () => {
    mutate.create.mockResolvedValue(undefined);
    const { result } = setup();

    await act(async () => {
      await result.current.createMemory(draft);
    });

    expect(setData).not.toHaveBeenCalled();
  });
});

describe('useMemories — deleting', () => {
  it('removes the memory and keeps the histogram consistent', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.deleteMemory('m1');
    });

    expect(mutate.remove).toHaveBeenCalledWith('/memories/m1');
    const next = applyUpdater(
      cache({
        items: [memory(), memory({ id: 'm2', category: 'event' })],
        total: 2,
        by_category: { preference: 1, event: 1 },
      })
    );
    expect(next?.items.map(m => m.id)).toEqual(['m2']);
    expect(next?.total).toBe(1);
    expect(next?.by_category).toEqual({ event: 1 });
  });

  it('never lets the total go negative when the cache lags behind', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.deleteMemory('ghost');
    });

    expect(applyUpdater(cache({ items: [], total: 0, by_category: {} }))?.total).toBe(0);
  });
});

describe('useMemories — updating', () => {
  it('merges the patch into the row and stamps it', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.updateMemory('m1', { content: 'Prefers bullet points' });
    });

    expect(mutate.update).toHaveBeenCalledWith('/memories/m1', {
      content: 'Prefers bullet points',
    });
    const next = applyUpdater(cache());
    expect(next?.items[0]).toMatchObject({ id: 'm1', content: 'Prefers bullet points' });
    expect(next?.items[0].updated_at).not.toBe(memory().updated_at);
  });

  it('moves the row between categories in the histogram', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.updateMemory('m1', { category: 'event' });
    });

    expect(applyUpdater(cache())?.by_category).toEqual({ event: 1 });
  });
});

describe('useMemories — pinning', () => {
  it('pins through the dedicated route without touching the counts', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.togglePin('m1', true);
    });

    expect(mutate.update).toHaveBeenCalledWith('/memories/m1/pin', { pinned: true });
    const next = applyUpdater(cache());
    expect(next?.items[0].pinned).toBe(true);
    expect(next?.by_category).toEqual({ preference: 1 });
  });
});

describe('useMemories — importing an export', () => {
  const file = new File(['content,category\nA fact,personal\n'], 'memories.csv');
  const report = (imported: number) => ({
    total: 2,
    imported,
    already_present: 2 - imported,
    duplicates: 0,
    invalid: 0,
  });

  it('sends the file as it is to the import route and answers what became of it', async () => {
    mutate.importFile.mockResolvedValue(report(2));
    const { result } = setup();

    let answered: Awaited<ReturnType<typeof result.current.importMemories>>;
    await act(async () => {
      answered = await result.current.importMemories(file);
    });

    expect(answered!).toEqual(report(2));
    const [endpoint, form] = mutate.importFile.mock.calls[0] as [string, FormData];
    expect(endpoint).toBe('/memories/import');
    expect(form.get('file')).toBe(file);
    // What was created has identifiers only the API knows: the list is read again.
    expect(refetchVerified).toHaveBeenCalledOnce();
  });

  it('does not read the list again for a file that brought nothing new', async () => {
    mutate.importFile.mockResolvedValue(report(0));
    const { result } = setup();

    await act(async () => {
      await result.current.importMemories(file);
    });

    expect(refetchVerified).not.toHaveBeenCalled();
  });

  it('still answers the report when the list cannot be read again', async () => {
    // A refresh that fails must not undo the thing it follows: the memories exist.
    mutate.importFile.mockResolvedValue(report(2));
    refetchVerified.mockResolvedValueOnce(false);
    const { result } = setup();

    let answered: Awaited<ReturnType<typeof result.current.importMemories>>;
    await act(async () => {
      answered = await result.current.importMemories(file);
    });

    expect(answered!).toEqual(report(2));
  });
});

describe('useMemories — wiping everything', () => {
  it('clears the whole store by default', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.deleteAllMemories();
    });

    expect(mutate.removeAll).toHaveBeenCalledWith('/memories');
    const next = applyUpdater(
      cache({ items: [memory(), memory({ id: 'm2', pinned: true })], total: 2 })
    );
    expect(next).toMatchObject({ items: [], total: 0, by_category: {} });
  });

  it('keeps the pinned memories when asked to', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.deleteAllMemories(true);
    });

    expect(mutate.removeAll).toHaveBeenCalledWith('/memories?preserve_pinned=true');
    const next = applyUpdater(
      cache({
        items: [memory(), memory({ id: 'm2', pinned: true, category: 'event' })],
        total: 2,
        by_category: { preference: 1, event: 1 },
      })
    );
    expect(next?.items.map(m => m.id)).toEqual(['m2']);
    expect(next?.total).toBe(1);
    expect(next?.by_category).toEqual({ event: 1 });
  });
});

describe('useMemories — the exact counts of the set (ADR-185)', () => {
  /** A page of one memory read from a set of 250: nothing here may be recounted from it. */
  const cutPage = (over: Partial<MemoryListResponse> = {}) =>
    cache({
      total: 250,
      by_category: { preference: 200, event: 50 },
      parts: { directives: 10, lasting: 40, passing: 200 },
      ...over,
    });

  it('moves the counts by the memory deleted, never recounting a page shorter than the set', async () => {
    const { result } = setup(cutPage());

    await act(async () => {
      await result.current.deleteMemory('m1');
    });

    const next = applyUpdater(cutPage());
    expect(next?.total).toBe(249);
    expect(next?.by_category).toEqual({ preference: 199, event: 50 });
    expect(next?.parts).toEqual({ directives: 10, lasting: 40, passing: 199 });
  });

  it('reads the list again after a deletion when the page was shorter than the set', async () => {
    // The deletion frees room on the page for a memory only the API can name.
    const { result } = setup(cutPage());

    await act(async () => {
      await result.current.deleteMemory('m1');
    });

    expect(refetchOutcome).toHaveBeenCalledOnce();
  });

  it('reads nothing again after a deletion when the page held the whole set', async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.deleteMemory('m1');
    });

    expect(refetchOutcome).not.toHaveBeenCalled();
  });

  it('counts a new memory in the part it stands in', async () => {
    mutate.create.mockResolvedValue(memory({ id: 'm2', category: 'event', pinned: true }));
    const { result } = setup(cutPage());

    await act(async () => {
      await result.current.createMemory({ content: 'A wedding in June', category: 'event' });
    });

    const next = applyUpdater(cutPage());
    expect(next?.total).toBe(251);
    expect(next?.by_category).toEqual({ preference: 200, event: 51 });
    expect(next?.parts).toEqual({ directives: 10, lasting: 41, passing: 200 });
  });

  it('follows a fact from one lifetime to the other when its pin changes', async () => {
    const { result } = setup(cutPage());

    await act(async () => {
      await result.current.togglePin('m1', true);
    });

    const next = applyUpdater(cutPage());
    expect(next?.parts).toEqual({ directives: 10, lasting: 41, passing: 199 });
    expect(next?.total).toBe(250);
  });

  it('follows a fact that becomes a rule, with the pin the API says a rule keeps', async () => {
    mutate.update.mockResolvedValue({ pinned: true });
    const { result } = setup(cutPage());

    await act(async () => {
      await result.current.updateMemory('m1', { category: 'procedural' });
    });

    const next = applyUpdater(cutPage());
    expect(next?.parts).toEqual({ directives: 11, lasting: 40, passing: 199 });
    expect(next?.by_category).toEqual({ preference: 199, event: 50, procedural: 1 });
    expect(next?.items[0]).toMatchObject({ category: 'procedural', pinned: true });
  });

  it('keeps what lasts at its exact size when the passing facts are wiped', async () => {
    const { result } = setup(cutPage());

    await act(async () => {
      await result.current.deleteAllMemories(true);
    });

    const next = applyUpdater(cutPage({ items: [memory(), memory({ id: 'm2', pinned: true })] }));
    expect(next?.items.map(m => m.id)).toEqual(['m2']);
    expect(next?.parts).toEqual({ directives: 10, lasting: 40, passing: 0 });
    // The sizes the API had stated, not the single row the page listed.
    expect(next?.total).toBe(50);
    expect(refetchOutcome).toHaveBeenCalledOnce();
  });

  it('leaves every part empty once everything is wiped', async () => {
    const { result } = setup(cutPage());

    await act(async () => {
      await result.current.deleteAllMemories();
    });

    expect(applyUpdater(cutPage())).toMatchObject({
      items: [],
      total: 0,
      by_category: {},
      parts: { directives: 0, lasting: 0, passing: 0 },
    });
  });

  it('states no part size an older API did not send, whatever changes', async () => {
    const { result } = setup();
    expect(result.current.parts).toBeUndefined();

    await act(async () => {
      await result.current.togglePin('m1', true);
    });

    expect(applyUpdater(cache())?.parts).toBeUndefined();
  });

  it('hands over the part sizes the API stated', () => {
    const { result } = setup(cutPage());

    expect(result.current.parts).toEqual({ directives: 10, lasting: 40, passing: 200 });
    expect(result.current.total).toBe(250);
  });
});

describe('useMemories — updaters on an empty cache', () => {
  it.each([
    [
      'create',
      (h: ReturnType<typeof useMemories>) => h.createMemory({ content: 'c', category: 'event' }),
    ],
    ['delete', (h: ReturnType<typeof useMemories>) => h.deleteMemory('m1')],
    ['update', (h: ReturnType<typeof useMemories>) => h.updateMemory('m1', { content: 'c' })],
    ['pin', (h: ReturnType<typeof useMemories>) => h.togglePin('m1', true)],
    ['wipe', (h: ReturnType<typeof useMemories>) => h.deleteAllMemories()],
  ])('%s leaves an empty cache untouched', async (_label, run) => {
    Object.values(mutate).forEach(m => m.mockResolvedValue(memory()));
    const { result } = setup();

    await act(async () => {
      await run(result.current);
    });

    expect(applyUpdater(undefined)).toBeUndefined();
  });
});
