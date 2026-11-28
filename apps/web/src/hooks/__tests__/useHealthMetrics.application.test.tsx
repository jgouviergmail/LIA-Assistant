import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { publishApplicationResources } from '@/lib/application-resources';

const { get, remove, useAuth } = vi.hoisted(() => ({
  get: vi.fn(),
  remove: vi.fn(),
  useAuth: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { get, delete: remove } };
});
import {
  eraseHealthKind,
  useHealthMetrics,
  type HealthMetricsAggregateResponse,
} from '../useHealthMetrics';

const aggregate = {
  period: 'day',
  from_ts: '2026-01-01T00:00:00Z',
  to_ts: '2026-01-02T00:00:00Z',
  points: [],
  averages: { heart_rate_avg: 80, steps_per_day_avg: 1000 },
};
const token = {
  id: 'token-one',
  token_prefix: 'hm_public',
  label: 'Watch',
  created_at: '2026-01-01T00:00:00Z',
  last_used_at: null,
  revoked_at: null,
};
beforeEach(() => {
  vi.resetAllMocks();
  useAuth.mockReturnValue({ user: { id: 'one' } });
  get.mockImplementation((endpoint: string) =>
    Promise.resolve(
      endpoint.startsWith('/health-metrics/aggregate') ? aggregate : { tokens: [token] }
    )
  );
});

describe('health management follows the active account', () => {
  it.each([
    ['settings', '/health-metrics/tokens'],
    ['data', '/health-metrics/aggregate?period=day'],
  ] as const)(
    'reads only the %s surface, including after invalidation',
    async (scope, endpoint) => {
      const { result } = renderHook(() => useHealthMetrics('day', scope));
      await waitFor(() => expect(result.current.isLoading).toBe(false));
      expect(get.mock.calls.map(([path]) => path)).toEqual([endpoint]);
      get.mockClear();
      act(() => publishApplicationResources('one', new Set(['health_metrics'])));
      await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
      expect(get.mock.calls.map(([path]) => path)).toEqual([endpoint]);
    }
  );

  it('refreshes after owned changes and ignores foreign invalidation', async () => {
    const { result } = renderHook(() => useHealthMetrics());
    await waitFor(() => expect(result.current.tokens).toHaveLength(1));
    get.mockClear();
    act(() => publishApplicationResources('foreign', new Set(['health_metrics'])));
    expect(get).not.toHaveBeenCalled();
    get.mockImplementation((endpoint: string) =>
      Promise.resolve(
        endpoint.startsWith('/health-metrics/aggregate')
          ? { ...aggregate, averages: { heart_rate_avg: null, steps_per_day_avg: null } }
          : { tokens: [] }
      )
    );
    act(() => publishApplicationResources('one', new Set(['health_metrics'])));
    await waitFor(() => expect(result.current.aggregate?.averages.heart_rate_avg).toBeNull());
    expect(result.current.tokens).toEqual([]);
  });

  it('re-reads in place, and withdraws old values when the reread fails', async () => {
    const { result } = renderHook(() => useHealthMetrics());
    await waitFor(() => expect(result.current.aggregate?.averages.heart_rate_avg).toBe(80));
    get.mockRejectedValue(new Error('offline'));
    act(() => publishApplicationResources('one', new Set(['health_metrics'])));
    // In place while it re-reads: a refresh is never a visible reload (owner
    // rule 2026-10-21) ...
    expect(result.current.aggregate?.averages.heart_rate_avg).toBe(80);
    // ... but a reread that failed cannot vouch for them: an erasure may be
    // the very change it was reading.
    await waitFor(() => expect(result.current.aggregate).toBeUndefined());
  });

  it('takes a revoked token off the list at once and re-reads the rest in place', async () => {
    const other = { ...token, id: 'token-two', label: 'Phone' };
    get.mockImplementation((endpoint: string) =>
      Promise.resolve(
        endpoint.startsWith('/health-metrics/aggregate') ? aggregate : { tokens: [token, other] }
      )
    );
    remove.mockResolvedValue(undefined);
    const { result } = renderHook(() => useHealthMetrics());
    await waitFor(() => expect(result.current.tokens).toHaveLength(2));
    const reread = Promise.withResolvers<unknown>();
    get.mockImplementation((endpoint: string) =>
      endpoint.startsWith('/health-metrics/tokens') ? reread.promise : Promise.resolve(aggregate)
    );
    let revoking!: Promise<void>;
    act(() => {
      revoking = result.current.revokeToken('token-one');
    });
    await waitFor(() => expect(result.current.tokens.map(row => row.id)).toEqual(['token-two']));
    expect(result.current.isLoading).toBe(false);
    await act(async () => {
      reread.resolve({ tokens: [other] });
      await revoking;
    });
    expect(result.current.tokens.map(row => row.id)).toEqual(['token-two']);
  });

  it('hides the previous owner while the new account reads remain pending', async () => {
    const { result, rerender } = renderHook(() => useHealthMetrics());
    await waitFor(() => expect(result.current.tokens).toHaveLength(1));
    useAuth.mockReturnValue({ user: { id: 'two' } });
    get.mockReturnValue(new Promise(() => {}));
    rerender();
    expect(result.current.aggregate).toBeUndefined();
    expect(result.current.tokens).toEqual([]);
    await waitFor(() => {
      expect(get).toHaveBeenCalledTimes(4);
      expect(result.current.isLoading).toBe(true);
    });
  });
});

describe('eraseHealthKind', () => {
  const shown: HealthMetricsAggregateResponse = {
    ...aggregate,
    period: 'day',
    points: [
      {
        bucket: '2026-01-01T00:00:00Z',
        heart_rate_avg: 70,
        heart_rate_min: 60,
        heart_rate_max: 90,
        steps_total: 4000,
        has_data: true,
      },
      {
        bucket: '2026-01-02T00:00:00Z',
        heart_rate_avg: 72,
        heart_rate_min: 61,
        heart_rate_max: 95,
        steps_total: null,
        has_data: true,
      },
    ],
  };

  it("erases one kind's figures and keeps the other's", () => {
    const erased = eraseHealthKind(shown, 'heart_rate');
    expect(erased.points.map(point => [point.heart_rate_avg, point.steps_total])).toEqual([
      [null, 4000],
      [null, null],
    ]);
    expect(erased.points.map(point => point.has_data)).toEqual([true, false]);
    expect(erased.averages).toEqual({ heart_rate_avg: null, steps_per_day_avg: 1000 });
  });

  it('erases every figure for a deletion of everything', () => {
    const erased = eraseHealthKind(shown, 'all');
    expect(erased.points.every(point => !point.has_data && point.steps_total === null)).toBe(true);
    expect(erased.averages).toEqual({ heart_rate_avg: null, steps_per_day_avg: null });
  });
});
