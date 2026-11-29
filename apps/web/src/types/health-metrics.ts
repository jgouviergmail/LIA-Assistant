/**
 * The health metrics' wire contract (`GET /health-metrics/aggregate`), mirrored from the API's
 * schemas: what the page draws and what a fixture may answer, without the hook that reads it.
 */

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
