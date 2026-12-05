'use client';

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowRight, Cpu } from '@/lib/icons';
import { NativeSelect } from '@/components/ui/native-select';
import { LeavingButton } from '@/components/ui/leaving-button';
import { FilterChip } from '@/components/ui/filter-chip';
import { metricKeys, type Measurements, type MetricKey, type ObservedModel } from './measurements';
import type { JourneyStep } from './journey';
import { formatCost, formatCount, formatDuration } from './format';
import { humanizeKey } from './facts';
import { observationKey as key } from './FactValues';
import { ObservationStatus } from './ObservationFacts';

export const comparisonModes = ['duration', 'tokens', 'euros'] as const;
export type ComparisonKind = 'all' | 'node' | 'llm';
const COMPARISON_PAGE = 60;
const tokenMetrics = [
  'inputTokens',
  'outputTokens',
  'cacheReadTokens',
  'cacheWriteTokens',
] as const;

export function formatMeasure(metric: MetricKey, value: number | null, locale: string): string {
  if (value === null) return '—';
  if (metric === 'costEur') return formatCost(value, locale);
  if (metric === 'durationMs') return formatDuration(value, locale);
  return formatCount(value, locale);
}

export function stepTitle(
  step: JourneyStep,
  translate: (key: string, options: { defaultValue: string }) => string
): string {
  const phase = step.events[0].phase;
  return translate(step.translationKey ?? key + 'phases.' + phase, {
    defaultValue: humanizeKey(phase),
  });
}

function MeasureBar({
  label,
  value,
  maximum,
  formatted,
}: {
  label: string;
  value: number;
  maximum: number;
  formatted: string;
}) {
  const scale = Math.max(maximum, value);
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={scale || 1}
      aria-valuenow={value}
      aria-valuetext={formatted}
      className="h-1.5 min-w-8 overflow-hidden rounded-full bg-muted"
    >
      <div
        className="h-full rounded-full bg-primary"
        style={{ width: `${scale > 0 ? Math.min(1, value / scale) * 100 : 0}%` }}
      />
    </div>
  );
}

/**
 * A step's measures, one per line: its short name, its value, its bar on the run's scale.
 * An invocation's wall time is no operation: it keeps its value, never a competing bar.
 */
export function MetricBars({
  values,
  maxima,
  compare = true,
}: {
  values: Measurements;
  maxima: Record<string, number>;
  compare?: boolean;
}) {
  const { t, i18n } = useTranslation();
  const shown = metricKeys.filter(metric => values[metric] !== null);
  if (!shown.length) return null;
  return (
    <dl className="grid grid-cols-[max-content_max-content_minmax(2rem,1fr)] items-center gap-x-2.5 gap-y-1 text-px-11">
      {shown.map(metric => {
        const value = values[metric] ?? 0;
        const formatted = formatMeasure(metric, value, i18n.language);
        return (
          <div key={metric} className="contents">
            <dt className="text-muted-foreground">{t(key + 'measures.short.' + metric)}</dt>
            <dd className="text-right font-medium tabular-nums">{formatted}</dd>
            <dd>
              {compare && (
                <MeasureBar
                  label={t(key + 'measures.' + metric)}
                  value={value}
                  maximum={maxima[metric] ?? 0}
                  formatted={formatted}
                />
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

/** The model a call named, its provider, and the revision the provider reported when it differs. */
export function ModelLine({ model }: { model: ObservedModel }) {
  const { t } = useTranslation();
  const labels = key + 'measures.';
  return (
    <p className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-px-11">
      <Cpu className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
      <span className="text-muted-foreground">
        {model.provider ?? t(labels + 'unknownProvider')}
      </span>
      <span aria-hidden="true" className="text-muted-foreground">
        ·
      </span>
      <code
        className="font-mono font-medium [overflow-wrap:anywhere]"
        title={t(labels + 'configuredModel')}
      >
        {model.requested ?? t(labels + 'unknownModel')}
      </code>
      {model.reported && (
        <>
          <ArrowRight className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
          <span className="sr-only">{t(labels + 'reportedModel')}</span>
          <code
            className="font-mono text-muted-foreground [overflow-wrap:anywhere]"
            title={t(labels + 'reportedModel')}
          >
            {model.reported}
          </code>
        </>
      )}
    </p>
  );
}

function ComparedModels({ step }: { step: JourneyStep }) {
  const { t } = useTranslation();
  const kind = step.events[0].kind;
  if (kind !== 'node' && kind !== 'llm') return null;
  if (!step.models.length)
    return <p className="text-px-11 text-muted-foreground">{t(key + 'measures.noLinkedCall')}</p>;
  return (
    <ul className="space-y-0.5">
      {step.models.map(model => (
        <li key={JSON.stringify(model)}>
          <ModelLine model={model} />
        </li>
      ))}
    </ul>
  );
}

export function MeasureComparison({
  steps,
  mode,
  kindFilter,
  onKindChange,
}: {
  steps: JourneyStep[];
  mode: (typeof comparisonModes)[number];
  kindFilter: ComparisonKind;
  onKindChange: (kind: ComparisonKind) => void;
}) {
  const { t, i18n } = useTranslation();
  const [tokenMetric, setTokenMetric] = useState<MetricKey>('inputTokens');
  const [limit, setLimit] = useState(COMPARISON_PAGE);
  const metric = mode === 'duration' ? 'durationMs' : mode === 'euros' ? 'costEur' : tokenMetric;
  const rows = steps
    .filter(step => kindFilter === 'all' || step.events[0].kind === kindFilter)
    .filter(step => step.events[0].kind !== 'invocation' && step.metrics[metric] !== null)
    .sort((left, right) => (right.metrics[metric] ?? 0) - (left.metrics[metric] ?? 0));
  const maximum = rows[0]?.metrics[metric] ?? 0;
  return (
    <section className="space-y-3" aria-label={t(key + 'views.' + mode)}>
      <div className="flex flex-wrap items-center gap-2">
        <div
          role="group"
          aria-label={t(key + 'measures.filter.label')}
          className="flex flex-wrap gap-2"
        >
          {(['all', 'node', 'llm'] as const).map(kind => (
            <FilterChip
              key={kind}
              size="compact"
              active={kindFilter === kind}
              label={t(key + 'measures.filter.' + kind)}
              onClick={() => {
                if (kindFilter === kind) return;
                setLimit(COMPARISON_PAGE);
                onKindChange(kind);
              }}
            />
          ))}
        </div>
        {mode === 'tokens' && (
          <NativeSelect
            aria-label={t(key + 'measures.chooseTokens')}
            value={tokenMetric}
            className="min-w-0 sm:w-auto"
            onChange={event => {
              const found = tokenMetrics.find(item => item === event.target.value);
              if (found) setTokenMetric(found);
            }}
          >
            {tokenMetrics.map(item => (
              <option key={item} value={item}>
                {t(key + 'measures.' + item)}
              </option>
            ))}
          </NativeSelect>
        )}
      </div>
      <details className="text-px-11 leading-relaxed text-muted-foreground">
        <summary className="min-h-8 cursor-pointer rounded-lg py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {t(key + 'measures.comparisonNotes')}
        </summary>
        <p className="mt-1">{t(key + 'measures.comparisonHelp')}</p>
      </details>
      <ol className="space-y-2">
        {rows.slice(0, limit).map((step, index) => {
          const title = stepTitle(step, t);
          const value = step.metrics[metric] ?? 0;
          const formatted = formatMeasure(metric, value, i18n.language);
          return (
            <li
              key={step.events[0].event_id}
              className="space-y-1.5 rounded-lg border bg-card px-3 py-2"
            >
              <div className="flex items-baseline gap-2 text-xs">
                <span className="text-muted-foreground tabular-nums">{index + 1}.</span>
                <span className="min-w-0 flex-1 font-semibold [overflow-wrap:anywhere]">
                  {title}
                </span>
                <span className="shrink-0 font-semibold tabular-nums">{formatted}</span>
              </div>
              <MeasureBar label={title} value={value} maximum={maximum} formatted={formatted} />
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-px-11 text-muted-foreground">
                <ObservationStatus status={step.status} />
                <span>{t(key + 'kinds.' + step.events[0].kind)}</span>
                <code className="font-mono [overflow-wrap:anywhere]">{step.events[0].phase}</code>
              </div>
              <ComparedModels step={step} />
            </li>
          );
        })}
      </ol>
      {rows.length > limit && (
        <LeavingButton
          variant="outline"
          className="w-full"
          onClick={() => setLimit(value => value + COMPARISON_PAGE)}
        >
          {t(key + 'moreSteps', {
            count: rows.length - limit,
            formatted: formatCount(rows.length - limit, i18n.language),
          })}
        </LeavingButton>
      )}
      {!rows.length && (
        <p className="rounded-lg border p-3 text-sm text-muted-foreground">
          {t(key + 'measures.noMeasurement')}
        </p>
      )}
    </section>
  );
}
