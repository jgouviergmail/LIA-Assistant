'use client';

import { useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Activity, Download, History } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { NativeSelect } from '@/components/ui/native-select';
import { EmptyState } from '@/components/ui/empty-state';
import { cn } from '@/lib/utils';
import { ExecutionOverview, type ExecutionView } from './ExecutionOverview';
import type { useDebugObservation } from './hooks/useDebugObservation';
import { runSummaries, runTimeline, type RunSummary } from './timeline';
import { RecordedFacts } from './RecordedFacts';
import { observationKey as key } from './FactValues';
import { formatCost, formatCount } from './format';
import { archived } from './archive';
import { STORED_MAX_BYTES } from './state';
import { useObservationDate } from './hooks/useObservationDate';

type Observation = ReturnType<typeof useDebugObservation>;

/** Exports only already-loaded technical facts, with the same strict allowlist as the archive. */
function exportSnapshot(observation: Observation, runId: string): void {
  const content = JSON.stringify({
    schema_version: 1,
    partial: true,
    run_id: runId,
    events: observation.state.events.filter(event => event.run_id === runId).map(archived),
  });
  const blob = new Blob([content], { type: 'application/json;charset=utf-8' });
  if (blob.size > STORED_MAX_BYTES) throw new Error('Export exceeds its bound');
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement('a');
    link.href = url;
    link.download = `lia-debug-${runId.slice(0, 24).replace(/[^\w-]/g, '_')}.json`;
    link.click();
  } finally {
    URL.revokeObjectURL(url);
  }
}

function StatusHeader({ observation }: { observation: Observation }) {
  const { t, i18n } = useTranslation();
  const { state, status } = observation;
  const lng = i18n.language;
  return (
    <div className="space-y-1.5 rounded-lg border bg-primary/5 px-3 py-1.5">
      <details className="text-xs leading-relaxed text-muted-foreground">
        <summary className="flex min-h-9 cursor-pointer items-center gap-2 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <span
            aria-hidden="true"
            className={cn(
              'h-2 w-2 shrink-0 rounded-full',
              status === 'observing'
                ? 'bg-success'
                : status === 'unavailable'
                  ? 'bg-destructive'
                  : 'bg-warning'
            )}
          />
          <span role="status" className="text-sm font-medium text-foreground">
            {t(key + status)}
          </span>
          <span className="ms-auto text-px-11 underline decoration-dotted underline-offset-2">
            {t(key + 'captureLimits')}
          </span>
        </summary>
        <p className="mb-1 mt-1">{t(key + 'partial')}</p>
        <p className="mb-1">{t(key + 'timingHelp')}</p>
      </details>
      {status === 'unavailable' && (
        <Button variant="outline" className="min-h-10" onClick={observation.retry}>
          {t('common.retry')}
        </Button>
      )}
      {!observation.storageAvailable && (
        <p className="text-xs text-muted-foreground">{t(key + 'storage_unavailable')}</p>
      )}
      {state.dropped > 0 && (
        <p className="text-xs text-warning">
          {t(key + 'losses', { count: state.dropped, formatted: formatCount(state.dropped, lng) })}
        </p>
      )}
      {state.evicted > 0 && (
        <p className="text-xs text-muted-foreground">
          {t(key + 'evicted', { count: state.evicted, formatted: formatCount(state.evicted, lng) })}
        </p>
      )}
    </div>
  );
}

function runLabel(
  run: RunSummary,
  t: TFunction,
  date: (value: string, compact?: boolean) => string,
  lng: string
): string {
  // Most telling first: a narrow list cuts the end of its line.
  return [
    date(run.startedAt, true),
    t(key + 'statuses.' + run.status),
    run.costEur === null ? null : formatCost(run.costEur, lng),
    t(key + 'runEvents', { count: run.events, formatted: formatCount(run.events, lng) }),
  ]
    .filter(part => part !== null)
    .join(' · ');
}

export function ObservationView({
  observation,
  className,
}: {
  observation: Observation;
  className?: string;
}) {
  const { t, i18n } = useTranslation();
  const date = useObservationDate();
  const [selected, setSelected] = useState<string | null>(null);
  const [view, setView] = useState<ExecutionView>('steps');
  const [exportError, setExportError] = useState(false);
  const { state, status } = observation;
  const runs = runSummaries(state.events);
  const runId = selected && runs.some(run => run.runId === selected) ? selected : runs[0]?.runId;
  const timeline = runId ? runTimeline(state.events, runId) : null;
  return (
    // A container: the views lay themselves out on the panel's width, never the window's.
    <div className={cn('@container space-y-2.5 px-4 py-2', className)}>
      <StatusHeader observation={observation} />
      {!timeline || !runId ? (
        <EmptyState icon={Activity} title={t(key + 'empty')} description={t(key + 'emptyHelp')} />
      ) : (
        <>
          <NativeSelect
            aria-label={t(key + 'execution')}
            value={runId}
            onChange={event => setSelected(event.target.value)}
            className="min-w-0"
          >
            {runs.map(run => (
              <option key={run.runId} value={run.runId}>
                {runLabel(run, t, date, i18n.language)}
              </option>
            ))}
          </NativeSelect>
          <ExecutionOverview
            key={`overview:${runId}`}
            timeline={timeline}
            view={view}
            onViewChange={setView}
          />
          <RecordedFacts
            key={`records:${runId}`}
            runId={runId}
            readRun={observation.readRun}
            enabled={status === 'observing'}
          />
          <div className="space-y-1.5 border-t pt-3">
            <Button
              variant="outline"
              className="min-h-10 w-full"
              onClick={() => {
                try {
                  exportSnapshot(observation, runId);
                  setExportError(false);
                } catch {
                  setExportError(true);
                }
              }}
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              {t(key + 'export')}
            </Button>
            <p className="text-px-11 text-muted-foreground">{t(key + 'exportHelp')}</p>
            {exportError && (
              <p role="alert" className="text-xs text-destructive">
                {t(key + 'exportError')}
              </p>
            )}
          </div>
        </>
      )}
      {observation.legacy.length > 0 && (
        <details className="rounded-lg border bg-card px-3">
          <summary className="flex min-h-10 cursor-pointer items-center gap-2 rounded-lg text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <History className="h-4 w-4 text-primary" aria-hidden="true" />
            {t(key + 'legacy')}
          </summary>
          <p className="mb-2 text-xs text-muted-foreground">{t(key + 'legacyHelp')}</p>
          <ol className="space-y-1 pb-3">
            {observation.legacy.map((entry, index) => (
              <li key={index} className="text-xs tabular-nums">
                {date(entry.timestamp)} ·{' '}
                {t(key + 'legacyCalls', {
                  count: entry.calls ?? 0,
                  formatted: entry.calls === null ? '—' : formatCount(entry.calls, i18n.language),
                })}
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}
