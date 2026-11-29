/**
 * HealthMetricsCharts — recharts-based visualization for health metrics.
 *
 * Displays a heart-rate line chart (with period-average reference line)
 * and a daily-steps bar chart (with period-average reference line).
 *
 * Phase: evolution — Health Metrics (iPhone Shortcuts integration)
 * Created: 2026-04-20
 */

'use client';

import { useMemo } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { useTranslation } from '@/i18n/client';
import { formatNumber } from '@/lib/format';
import type { Language } from '@/i18n/settings';
import type { HealthMetricsAggregateResponse, HealthMetricsPeriod } from '@/hooks/useHealthMetrics';

interface HealthMetricsChartsProps {
  lng: Language;
  aggregate: HealthMetricsAggregateResponse | undefined;
  period: HealthMetricsPeriod;
}

type ChartRow = {
  bucket: string;
  label: string;
  heart_rate_avg: number | null;
  steps_total: number | null;
};

/**
 * Recharts tooltip styling pinned to shadcn's popover CSS variables so the
 * tooltip respects the active theme (light / dark). Without this override
 * recharts renders a white card with light-grey labels — unreadable in dark
 * mode and low-contrast in light mode.
 */
const TOOLTIP_CONTENT_STYLE: React.CSSProperties = {
  backgroundColor: 'var(--color-popover)',
  borderColor: 'var(--color-border)',
  borderRadius: '6px',
  color: 'var(--color-popover-foreground)',
};
const TOOLTIP_LABEL_STYLE: React.CSSProperties = {
  color: 'var(--color-popover-foreground)',
  fontWeight: 500,
};
const TOOLTIP_ITEM_STYLE: React.CSSProperties = {
  color: 'var(--color-popover-foreground)',
};

function formatBucket(iso: string, period: HealthMetricsPeriod, lng: Language): string {
  const d = new Date(iso);
  const locale = lng;
  if (period === 'hour') {
    return d.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
  }
  if (period === 'day') {
    return d.toLocaleDateString(locale, { weekday: 'short', day: '2-digit', month: 'short' });
  }
  if (period === 'week') {
    return d.toLocaleDateString(locale, { day: '2-digit', month: 'short' });
  }
  if (period === 'month') {
    return d.toLocaleDateString(locale, { month: 'short', year: 'numeric' });
  }
  return d.toLocaleDateString(locale, { year: 'numeric' });
}

export function HealthMetricsCharts({ lng, aggregate, period }: HealthMetricsChartsProps) {
  const { t } = useTranslation(lng, 'translation');

  const rows: ChartRow[] = useMemo(() => {
    if (!aggregate) return [];
    return aggregate.points.map(p => ({
      bucket: p.bucket,
      label: formatBucket(p.bucket, period, lng),
      heart_rate_avg: p.heart_rate_avg,
      steps_total: p.steps_total,
    }));
  }, [aggregate, period, lng]);

  const hasHrData = rows.some(r => r.heart_rate_avg !== null);
  const hasStepsData = rows.some(r => r.steps_total !== null);

  const hrAvg = aggregate?.averages.heart_rate_avg ?? null;
  const stepsAvg = aggregate?.averages.steps_per_day_avg ?? null;

  return (
    <div className="space-y-8">
      {/* Heart rate */}
      <div className="rounded-lg border bg-card p-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2 mb-3">
          <h4 className="text-sm font-semibold">{t('healthMetrics.charts.heartRate')}</h4>
          {hrAvg !== null && (
            <span className="text-xs text-muted-foreground">
              {t('healthMetrics.charts.averageLabel')}&nbsp;:{' '}
              <span className="font-medium">{formatNumber(Math.round(hrAvg), lng)}</span> bpm
            </span>
          )}
        </div>
        {hasHrData ? (
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={rows} margin={{ top: 5, right: 12, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} minTickGap={16} />
              <YAxis
                tick={{ fontSize: 11 }}
                tickFormatter={value => formatNumber(Number(value), lng)}
              />
              <Tooltip
                contentStyle={TOOLTIP_CONTENT_STYLE}
                labelStyle={TOOLTIP_LABEL_STYLE}
                itemStyle={TOOLTIP_ITEM_STYLE}
                cursor={{ stroke: 'var(--color-muted-foreground)', strokeOpacity: 0.3 }}
                formatter={value =>
                  value == null
                    ? '—'
                    : `${formatNumber(Math.round(Number(Array.isArray(value) ? value[0] : value)), lng)} bpm`
                }
              />
              {hrAvg !== null && (
                <ReferenceLine
                  y={hrAvg}
                  stroke="#6366f1"
                  strokeDasharray="4 4"
                  label={{
                    value: t('healthMetrics.charts.averageLabel'),
                    position: 'insideTopRight',
                    fontSize: 10,
                    fill: '#6366f1',
                  }}
                />
              )}
              <Line
                type="monotone"
                dataKey="heart_rate_avg"
                name={t('healthMetrics.charts.heartRate')}
                stroke="#ef4444"
                strokeWidth={2}
                dot={{ r: 2 }}
                connectNulls={false}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <p className="text-sm text-muted-foreground italic py-6 text-center">
            {t('healthMetrics.charts.empty')}
          </p>
        )}
      </div>

      {/* Steps */}
      <div className="rounded-lg border bg-card p-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2 mb-3">
          <h4 className="text-sm font-semibold">{t('healthMetrics.charts.steps')}</h4>
          {stepsAvg !== null && (
            <span className="text-xs text-muted-foreground">
              {t('healthMetrics.charts.averageLabel')}&nbsp;:{' '}
              <span className="font-medium">{formatNumber(Math.round(stepsAvg), lng)}</span>&nbsp;
              {t('healthMetrics.charts.stepsPerDay')}
            </span>
          )}
        </div>
        {hasStepsData ? (
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={rows} margin={{ top: 5, right: 12, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} minTickGap={16} />
              <YAxis
                tick={{ fontSize: 11 }}
                tickFormatter={value => formatNumber(Number(value), lng)}
              />
              <Tooltip
                contentStyle={TOOLTIP_CONTENT_STYLE}
                labelStyle={TOOLTIP_LABEL_STYLE}
                itemStyle={TOOLTIP_ITEM_STYLE}
                cursor={{ fill: 'var(--color-muted-foreground)', fillOpacity: 0.1 }}
                formatter={value =>
                  value == null
                    ? '—'
                    : `${formatNumber(Math.round(Number(Array.isArray(value) ? value[0] : value)), lng)} ${t('healthMetrics.charts.stepsUnit')}`
                }
              />
              {stepsAvg !== null && (
                <ReferenceLine
                  y={stepsAvg}
                  stroke="#10b981"
                  strokeDasharray="4 4"
                  label={{
                    value: t('healthMetrics.charts.averageLabel'),
                    position: 'insideTopRight',
                    fontSize: 10,
                    fill: '#10b981',
                  }}
                />
              )}
              <Bar
                dataKey="steps_total"
                name={t('healthMetrics.charts.steps')}
                fill="#22c55e"
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="text-sm text-muted-foreground italic py-6 text-center">
            {t('healthMetrics.charts.empty')}
          </p>
        )}
      </div>
    </div>
  );
}
