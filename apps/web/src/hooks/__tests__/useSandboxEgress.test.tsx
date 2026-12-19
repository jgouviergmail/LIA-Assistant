/**
 * useSandboxEgress (ADR-298) — the two reads, the exact total, and the
 * optimistic edits that roll back when the server refuses.
 */

import { renderHook, waitFor } from '@testing-library/react';
import { act } from 'react';
import { describe, expect, it, vi, beforeEach } from 'vitest';

import { ApiError } from '@/lib/api-client';

const queries = vi.hoisted(() => ({
  byPath: {} as Record<string, { data: unknown; loading: boolean; error: Error | null }>,
  paths: [] as string[],
  refetch: vi.fn(),
  /** The grants' re-read: whether its answer landed. */
  reread: Promise.resolve(true) as Promise<boolean>,
}));
const mutation = vi.hoisted(() => ({
  calls: [] as Array<{ method: string; endpoint: string; body: unknown }>,
  /** What a successful call answers (the stored row for a POST). */
  answer: undefined as unknown,
  fail: false,
  /** What a failing call throws — a transient 500 unless a test names a refusal. */
  error: null as Error | null,
}));

vi.mock('@/hooks/useApiQuery', () => ({
  useApiQuery: (path: string) => {
    queries.paths.push(path);
    const q = queries.byPath[path] ?? { data: null, loading: false, error: null };
    return {
      ...q,
      refetch: queries.refetch,
      refetchVerified: () => queries.reread,
      refetchOutcome: async () => ((await queries.reread) ? 'accepted' : 'failed'),
    };
  },
}));
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: ({ method }: { method: string }) => ({
    mutate: async (endpoint: string, body?: unknown) => {
      mutation.calls.push({ method, endpoint, body });
      if (mutation.fail) throw mutation.error ?? new ApiError('refused', 500);
      return mutation.answer;
    },
    loading: false,
    error: null,
    data: null,
  }),
}));

import { GRANTS_PATH, REACHABLE_PATH, useSandboxEgress } from '@/hooks/useSandboxEgress';

function seed(total = 2) {
  queries.byPath[REACHABLE_PATH] = {
    data: {
      items: [{ host: 'api.search.brave.com', status: 'connector', connector: 'brave_search' }],
      ask_enabled: true,
    },
    loading: false,
    error: null,
  };
  queries.byPath[GRANTS_PATH] = {
    data: {
      items: [
        {
          id: 'g-1',
          host: 'a.example',
          share_turn_data: true,
          created_at: '2026-09-18T08:00:00Z',
          last_used_at: null,
        },
        {
          id: 'g-2',
          host: 'b.example',
          share_turn_data: false,
          created_at: '2026-09-18T08:00:00Z',
          last_used_at: null,
        },
      ],
      total,
      limit: 50,
      offset: 0,
      max_limit: 50,
      max_per_user: 50,
    },
    loading: false,
    error: null,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  queries.byPath = {};
  queries.reread = Promise.resolve(true);
  queries.paths = [];
  mutation.calls = [];
  mutation.fail = false;
  mutation.error = null;
  mutation.answer = undefined;
});

describe('useSandboxEgress', () => {
  it('reads the two surfaces and hands the exact total, never the page length', () => {
    seed(7);
    const { result } = renderHook(() => useSandboxEgress());
    expect(queries.paths).toEqual(expect.arrayContaining([REACHABLE_PATH, GRANTS_PATH]));
    expect(result.current.reachable).toHaveLength(1);
    expect(result.current.askEnabled).toBe(true);
    expect(result.current.grants).toHaveLength(2);
    expect(result.current.total).toBe(7);
    expect(result.current.maxPerUser).toBe(50);
  });

  it('is unavailable on a 404 and in error on anything else', () => {
    seed();
    queries.byPath[REACHABLE_PATH].error = new ApiError('gone', 404);
    let hook = renderHook(() => useSandboxEgress());
    expect(hook.result.current.unavailable).toBe(true);
    expect(hook.result.current.loadError).toBe(false);

    queries.byPath[REACHABLE_PATH].error = new Error('network');
    hook = renderHook(() => useSandboxEgress());
    expect(hook.result.current.unavailable).toBe(false);
    expect(hook.result.current.loadError).toBe(true);
  });

  it('changes a scope optimistically and keeps it once the server accepts', async () => {
    seed();
    const { result } = renderHook(() => useSandboxEgress());
    let ok = false;
    await act(async () => {
      ok = await result.current.setScope('g-1', false);
    });
    expect(ok).toBe(true);
    expect(mutation.calls).toEqual([
      { method: 'PATCH', endpoint: '/sandbox/egress-grants/g-1', body: { share_turn_data: false } },
    ]);
    expect(result.current.grants.find(g => g.id === 'g-1')?.share_turn_data).toBe(false);
  });

  it('rolls a refused scope change back', async () => {
    seed();
    mutation.fail = true;
    const { result } = renderHook(() => useSandboxEgress());
    let ok = true;
    await act(async () => {
      ok = await result.current.setScope('g-1', false);
    });
    expect(ok).toBe(false);
    await waitFor(() =>
      expect(result.current.grants.find(g => g.id === 'g-1')?.share_turn_data).toBe(true)
    );
  });

  it('revokes optimistically, lowering the exact total by one', async () => {
    seed(2);
    const { result } = renderHook(() => useSandboxEgress());
    await act(async () => {
      await result.current.revoke('g-2');
    });
    expect(mutation.calls).toEqual([
      { method: 'DELETE', endpoint: '/sandbox/egress-grants/g-2', body: undefined },
    ]);
    expect(result.current.grants.map(g => g.id)).toEqual(['g-1']);
    expect(result.current.total).toBe(1);
  });

  it('puts a grant back when the revoke is refused', async () => {
    seed(2);
    mutation.fail = true;
    const { result } = renderHook(() => useSandboxEgress());
    let ok = true;
    await act(async () => {
      ok = await result.current.revoke('g-2');
    });
    expect(ok).toBe(false);
    await waitFor(() => expect(result.current.grants).toHaveLength(2));
    expect(result.current.total).toBe(2);
  });

  it('refetch asks both surfaces again and drops the overrides only once the grants landed', async () => {
    seed();
    const landed = Promise.withResolvers<boolean>();
    queries.reread = landed.promise;
    const { result } = renderHook(() => useSandboxEgress());
    await act(async () => {
      await result.current.revoke('g-2');
    });
    act(() => result.current.refetch());
    expect(queries.refetch).toHaveBeenCalledTimes(1);
    // Re-reading: the revoked grant stays off the list, never back for the read's duration.
    expect(result.current.grants).toHaveLength(1);
    await act(async () => {
      landed.resolve(true);
      await landed.promise;
    });
    await waitFor(() => expect(result.current.grants).toHaveLength(2));
  });

  it('revokes every grant in one request, says how many, and shows none once answered', async () => {
    // Seven held, two on the page: the server revoked them ALL, so the exact total is zero
    // at once, never « five » until the re-read lands.
    seed(7);
    mutation.answer = { revoked: 7 };
    const landed = Promise.withResolvers<boolean>();
    queries.reread = landed.promise;
    const { result } = renderHook(() => useSandboxEgress());
    let count: number | null = null;
    await act(async () => {
      count = await result.current.revokeAll();
    });
    expect(count).toBe(7);
    expect(mutation.calls).toEqual([
      { method: 'DELETE', endpoint: '/sandbox/egress-grants/all', body: undefined },
    ]);
    expect(result.current.grants).toEqual([]);
    expect(result.current.total).toBe(0);
    // Both surfaces are read again; the list follows the server once its answer lands.
    expect(queries.refetch).toHaveBeenCalledTimes(1);
    await act(async () => {
      landed.resolve(true);
      await landed.promise;
    });
    expect(result.current.grants).toEqual([]);
  });

  it('shows any fresher read after revoking all, even when its own re-read failed', async () => {
    // The re-read that followed « revoke all » failed; a host allowed next is read by the
    // form's own refresh: that fresher page is the server's word, shown as it is.
    seed(2);
    mutation.answer = { revoked: 2 };
    queries.reread = Promise.resolve(false);
    const { result, rerender } = renderHook(() => useSandboxEgress());
    await act(async () => {
      await result.current.revokeAll();
    });
    expect(result.current.total).toBe(0);
    const fresh = {
      items: [
        {
          id: 'g-9',
          host: 'registry.npmjs.org',
          share_turn_data: false,
          created_at: '2026-12-18T08:00:00Z',
          last_used_at: null,
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
      max_limit: 50,
      max_per_user: 50,
    };
    queries.byPath[GRANTS_PATH] = { data: fresh, loading: false, error: null };
    rerender();
    expect(result.current.grants.map(g => g.host)).toEqual(['registry.npmjs.org']);
    expect(result.current.total).toBe(1);
  });

  it('keeps every grant when revoking all is refused, and says it with a null', async () => {
    seed(2);
    mutation.fail = true;
    const { result } = renderHook(() => useSandboxEgress());
    let count: number | null = 0;
    await act(async () => {
      count = await result.current.revokeAll();
    });
    expect(count).toBeNull();
    expect(result.current.grants).toHaveLength(2);
    expect(result.current.total).toBe(2);
    expect(queries.refetch).not.toHaveBeenCalled();
  });

  it('keeps the overrides when the re-read of the grants failed', async () => {
    seed();
    queries.reread = Promise.resolve(false);
    const { result } = renderHook(() => useSandboxEgress());
    await act(async () => {
      await result.current.revoke('g-2');
    });
    await act(async () => {
      result.current.refetch();
      await queries.reread;
    });
    expect(result.current.grants).toHaveLength(1);
  });
});

describe('useSandboxEgress — allowing a host from the settings (ADR-327 lot 3)', () => {
  it('posts the host and its scope, then reads the grants again', async () => {
    seed();
    mutation.answer = {
      id: 'g-9',
      host: 'registry.npmjs.org',
      share_turn_data: false,
      created_at: '2026-09-30T08:00:00Z',
      last_used_at: null,
    };
    const { result } = renderHook(() => useSandboxEgress());
    let outcome: Awaited<ReturnType<typeof result.current.add>> | null = null;
    await act(async () => {
      outcome = await result.current.add('Registry.NPMJS.org.', false);
    });
    // The server's spelling — the one the list shows — never what was typed.
    expect(outcome).toEqual({ ok: true, host: 'registry.npmjs.org' });
    expect(mutation.calls).toEqual([
      {
        method: 'POST',
        endpoint: '/sandbox/egress-grants',
        body: { host: 'Registry.NPMJS.org.', share_turn_data: false },
      },
    ]);
    expect(queries.refetch).toHaveBeenCalledTimes(1);
  });

  it('shows the scope the server stored, not an earlier toggle of this session', async () => {
    seed();
    const { result } = renderHook(() => useSandboxEgress());
    await act(async () => {
      await result.current.setScope('g-1', false);
    });
    expect(result.current.grants.find(g => g.id === 'g-1')?.share_turn_data).toBe(false);
    // Allowing the same host again WITH the data: the server's row wins.
    mutation.answer = {
      id: 'g-1',
      host: 'a.example',
      share_turn_data: true,
      created_at: '2026-09-18T08:00:00Z',
      last_used_at: null,
    };
    await act(async () => {
      await result.current.add('a.example', true);
    });
    expect(result.current.grants.find(g => g.id === 'g-1')?.share_turn_data).toBe(true);
  });

  it('hands back the code of a refusal the settings can name', async () => {
    seed();
    mutation.fail = true;
    mutation.error = new ApiError('refused', 409, {
      detail: { code: 'egress_grant_limit_reached' },
    });
    const { result } = renderHook(() => useSandboxEgress());
    let outcome: Awaited<ReturnType<typeof result.current.add>> | null = null;
    await act(async () => {
      outcome = await result.current.add('pypi.org', true);
    });
    expect(outcome).toEqual({ ok: false, code: 'egress_grant_limit_reached' });
    expect(queries.refetch).not.toHaveBeenCalled();
  });

  it('hands back no code for a failure it cannot name', async () => {
    seed();
    mutation.fail = true;
    const { result } = renderHook(() => useSandboxEgress());
    let outcome: Awaited<ReturnType<typeof result.current.add>> | null = null;
    await act(async () => {
      outcome = await result.current.add('pypi.org', true);
    });
    expect(outcome).toEqual({ ok: false, code: null });
  });
});

describe('the pure helpers', () => {
  const rows = [
    { id: 'a', host: 'a.example', share_turn_data: true, created_at: 't', last_used_at: null },
    { id: 'b', host: 'b.example', share_turn_data: false, created_at: 't', last_used_at: null },
  ];

  it('applyOverrides drops revoked rows and rewrites edited scopes only', async () => {
    const { applyOverrides } = await import('@/hooks/useSandboxEgress');
    const out = applyOverrides(rows, new Set(['b']), { a: false });
    expect(out).toEqual([{ ...rows[0], share_turn_data: false }]);
  });

  it('exactTotal starts from the server total and subtracts only revokes on the page', async () => {
    const { exactTotal } = await import('@/hooks/useSandboxEgress');
    const page = { items: rows, total: 9, limit: 50, offset: 0, max_limit: 50, max_per_user: 50 };
    expect(exactTotal(page, new Set(['b', 'zz']))).toBe(8);
    expect(exactTotal(null, new Set(['b']))).toBe(0);
  });

  it('readFailure ranks a 404 above a transient failure', async () => {
    const { readFailure } = await import('@/hooks/useSandboxEgress');
    expect(readFailure([null, null])).toBeNull();
    expect(readFailure([new Error('x'), null])).toBe('error');
    expect(readFailure([new Error('x'), new ApiError('gone', 404)])).toBe('unavailable');
  });
});
