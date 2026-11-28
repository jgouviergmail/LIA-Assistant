import { useCallback } from 'react';
import { useApplicationAccountQuery } from './useApplicationAccountQuery';
import { useApplicationResourceSync } from './useApplicationResourceSync';
import { useApiMutation } from './useApiMutation';

/**
 * Aggregation period matching backend HEALTH_METRICS_PERIODS constant.
 */
export type HealthMetricsPeriod = 'hour' | 'day' | 'week' | 'month' | 'year';

/**
 * Sample kind discriminator matching backend HEALTH_METRICS_KINDS.
 */
export type HealthMetricsKind = 'heart_rate' | 'steps';

/**
 * One aggregated bucket as returned by /health-metrics/aggregate.
 */
export interface HealthMetricsAggregatePoint {
  bucket: string;
  heart_rate_avg: number | null;
  heart_rate_min: number | null;
  heart_rate_max: number | null;
  steps_total: number | null;
  has_data: boolean;
}

export interface HealthMetricsPeriodAverages {
  heart_rate_avg: number | null;
  steps_per_day_avg: number | null;
}

export interface HealthMetricsAggregateResponse {
  period: HealthMetricsPeriod;
  from_ts: string;
  to_ts: string;
  points: HealthMetricsAggregatePoint[];
  averages: HealthMetricsPeriodAverages;
}

/**
 * The aggregate with a deleted kind's figures erased — or every figure, for a
 * deletion of everything. A confirmed erasure leaves the screen at once, the
 * rest staying in place until the re-read answers (owner rule 2026-11-26).
 */
export function eraseHealthKind(
  aggregate: HealthMetricsAggregateResponse,
  kind: HealthMetricsKind | 'all'
): HealthMetricsAggregateResponse {
  const heart = kind === 'heart_rate' || kind === 'all';
  const steps = kind === 'steps' || kind === 'all';
  return {
    ...aggregate,
    points: aggregate.points.map(point => {
      const erased = {
        ...point,
        heart_rate_avg: heart ? null : point.heart_rate_avg,
        heart_rate_min: heart ? null : point.heart_rate_min,
        heart_rate_max: heart ? null : point.heart_rate_max,
        steps_total: steps ? null : point.steps_total,
      };
      const figures = [
        erased.heart_rate_avg,
        erased.heart_rate_min,
        erased.heart_rate_max,
        erased.steps_total,
      ];
      return { ...erased, has_data: figures.some(figure => figure !== null) };
    }),
    averages: {
      heart_rate_avg: heart ? null : aggregate.averages.heart_rate_avg,
      steps_per_day_avg: steps ? null : aggregate.averages.steps_per_day_avg,
    },
  };
}

/**
 * Ingestion token row (no raw secret).
 */
export interface HealthMetricsTokenRow {
  id: string;
  token_prefix: string;
  label: string | null;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface HealthMetricsTokenListResponse {
  tokens: HealthMetricsTokenRow[];
}

/**
 * Response returned once after creating a token — `token` is the raw value
 * and will never be returned again.
 */
export interface HealthMetricsTokenCreateResponse {
  id: string;
  token: string;
  token_prefix: string;
  label: string | null;
  created_at: string;
}

export interface HealthMetricsDeleteResponse {
  scope: 'all' | 'kind';
  kind: HealthMetricsKind | null;
  affected_rows: number;
}

/**
 * Hook for the Health Metrics feature (ingestion tokens + aggregated charts).
 *
 * Consumes:
 *   GET    /api/v1/health-metrics/aggregate
 *   GET    /api/v1/health-metrics/tokens
 *   POST   /api/v1/health-metrics/tokens
 *   DELETE /api/v1/health-metrics/tokens/{id}
 *   DELETE /api/v1/health-metrics
 *   DELETE /api/v1/health-metrics/all
 */
export function useHealthMetrics(
  period: HealthMetricsPeriod = 'day',
  scope: 'all' | 'settings' | 'data' = 'all'
) {
  const readsData = scope !== 'settings';
  const readsTokens = scope !== 'data';
  // Aggregated chart data
  const aggregateQuery = useApplicationAccountQuery<HealthMetricsAggregateResponse>(
    `/health-metrics/aggregate?period=${period}`,
    'useHealthMetrics',
    readsData
  );
  const {
    data: aggregate,
    loading: aggregateLoading,
    error: aggregateError,
    refetch: refetchAggregate,
    ownerId,
    isCurrent,
    setData: setAggregate,
  } = aggregateQuery;

  // Token listing
  const tokenQuery = useApplicationAccountQuery<HealthMetricsTokenListResponse>(
    '/health-metrics/tokens',
    'useHealthMetrics',
    readsTokens
  );
  const {
    data: tokensData,
    loading: tokensLoading,
    error: tokensError,
    refetch: refetchTokens,
    setData: setTokens,
  } = tokenQuery;
  // Re-read in place: what is on screen stays until the answers land — a
  // refresh is never a visible reload (owner rule 2026-10-21). A reread that
  // fails cannot vouch for what is on screen (an erasure may be the very change
  // it was reading), so that part is withdrawn, and the failure still reaches
  // the sync, which says so.
  const refreshHealth = useCallback(async () => {
    const [aggregateRead, tokensRead] = await Promise.allSettled([
      readsData ? refetchAggregate() : Promise.resolve(),
      readsTokens ? refetchTokens() : Promise.resolve(),
    ]);
    if (aggregateRead.status === 'rejected') setAggregate(undefined);
    if (tokensRead.status === 'rejected') setTokens(undefined);
    const failure = [aggregateRead, tokensRead].find(
      (read): read is PromiseRejectedResult => read.status === 'rejected'
    );
    if (failure) throw failure.reason;
  }, [readsData, readsTokens, refetchAggregate, refetchTokens, setAggregate, setTokens]);
  const releaseHealth = useCallback(() => {}, []);
  useApplicationResourceSync(ownerId, 'health_metrics', refreshHealth, releaseHealth);

  const { mutate: createTokenMutate, loading: creatingToken } = useApiMutation<
    { label?: string },
    HealthMetricsTokenCreateResponse
  >({
    method: 'POST',
    componentName: 'useHealthMetrics',
    retainResponse: false,
  });

  const { mutate: revokeTokenMutate } = useApiMutation({
    method: 'DELETE',
    componentName: 'useHealthMetrics',
  });

  const { mutate: deleteKindMutate, loading: deletingKind } = useApiMutation<
    undefined,
    HealthMetricsDeleteResponse
  >({
    method: 'DELETE',
    componentName: 'useHealthMetrics',
  });

  const { mutate: deleteAllMutate, loading: deletingAll } = useApiMutation<
    undefined,
    HealthMetricsDeleteResponse
  >({
    method: 'DELETE',
    componentName: 'useHealthMetrics',
  });

  // v1.17.2 — assistant toggle
  const { mutate: updateAgentsPreferenceMutate, loading: updatingAgentsPreference } =
    useApiMutation<
      { health_metrics_agents_enabled: boolean },
      { health_metrics_agents_enabled: boolean; message: string }
    >({
      method: 'PATCH',
      componentName: 'useHealthMetrics',
    });

  const createToken = useCallback(
    async (label?: string): Promise<HealthMetricsTokenCreateResponse | null> => {
      if (!isCurrent()) return null;
      const result = await createTokenMutate('/health-metrics/tokens', { label });
      if (!isCurrent()) return null;
      if (result) {
        await refetchTokens();
      }
      return isCurrent() ? (result ?? null) : null;
    },
    [createTokenMutate, refetchTokens, isCurrent]
  );

  const revokeToken = useCallback(
    async (tokenId: string) => {
      if (!isCurrent()) return;
      await revokeTokenMutate(`/health-metrics/tokens/${tokenId}`);
      if (!isCurrent()) return;
      // The revoked token leaves at once; the list is re-read in place.
      setTokens(previous =>
        previous ? { tokens: previous.tokens.filter(token => token.id !== tokenId) } : previous
      );
      await refetchTokens();
    },
    [revokeTokenMutate, refetchTokens, isCurrent, setTokens]
  );

  const deleteKind = useCallback(
    async (kind: HealthMetricsKind) => {
      if (!isCurrent()) return;
      const result = await deleteKindMutate(`/health-metrics?kind=${kind}`);
      if (!isCurrent()) return;
      if (result) setAggregate(previous => previous && eraseHealthKind(previous, kind));
      await refetchAggregate();
      return isCurrent() ? result : undefined;
    },
    [deleteKindMutate, refetchAggregate, isCurrent, setAggregate]
  );

  const deleteAll = useCallback(async () => {
    if (!isCurrent()) return;
    const result = await deleteAllMutate('/health-metrics/all');
    if (!isCurrent()) return;
    if (result) setAggregate(previous => previous && eraseHealthKind(previous, 'all'));
    await refetchAggregate();
    return isCurrent() ? result : undefined;
  }, [deleteAllMutate, refetchAggregate, isCurrent, setAggregate]);

  const updateAgentsEnabled = useCallback(
    async (enabled: boolean) => {
      if (!isCurrent()) return;
      return updateAgentsPreferenceMutate('/auth/me/health-metrics-agents-preference', {
        health_metrics_agents_enabled: enabled,
      });
    },
    [updateAgentsPreferenceMutate, isCurrent]
  );

  return {
    // Data
    aggregate,
    tokens: tokensData?.tokens ?? [],

    // Loading states
    isLoading: (readsData && aggregateLoading) || (readsTokens && tokensLoading),
    error: (readsData && aggregateError) || (readsTokens && tokensError) || null,
    isCreatingToken: creatingToken,
    isDeleting: deletingKind || deletingAll,
    isUpdatingAgentsPreference: updatingAgentsPreference,

    // Actions
    createToken,
    revokeToken,
    deleteKind,
    deleteAll,
    updateAgentsEnabled,

    // Refetch
    refetchAggregate,
    refetchTokens,
  };
}
