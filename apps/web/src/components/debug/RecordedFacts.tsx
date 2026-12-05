'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { ChevronRight, Database, RefreshCw } from '@/lib/icons';
import type { RunHistory } from './history';
import { FactList } from './FactList';
import { InlineValue, fieldLabel, observationKey as key } from './FactValues';
import { formatCost, formatCount } from './format';
import { useObservationDate } from './hooks/useObservationDate';
import { billedAmount } from './amount';

export type ReadRun = (runId: string, signal: AbortSignal) => Promise<RunHistory>;
type Family = 'invocations' | 'calls' | 'decisions' | 'actions' | 'consultations';
type Row = RunHistory['calls']['rows'][number];

/** The columns a record is recognised by, in reading order; every column is one fold away. */
const HEADLINES: Record<Family, readonly string[]> = {
  invocations: ['created_at', 'kind', 'phase', 'end_state'],
  calls: [
    'created_at',
    'node_name',
    'model_name',
    'prompt_tokens',
    'completion_tokens',
    'cost_eur',
    'latency_ms',
    'status',
  ],
  decisions: ['started_at', 'route', 'execution_mode', 'outcome', 'stop_reason'],
  actions: ['claimed_at', 'tool_name', 'status', 'mutation_policy'],
  consultations: ['occurred_at', 'tool_name', 'outcome', 'duration_ms'],
};
const FAMILIES: readonly Family[] = [
  'invocations',
  'calls',
  'decisions',
  'actions',
  'consultations',
];

function RecordRow({ family, row }: { family: Family; row: Row }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <li className="min-w-0 rounded-lg border bg-background">
      <details
        open={open}
        onToggle={event => setOpen(event.currentTarget.open)}
        className="group/record"
      >
        <summary className="flex cursor-pointer list-none items-start gap-1.5 rounded-lg px-2.5 py-1.5 text-px-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
          <ChevronRight
            className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary transition-transform group-open/record:rotate-90"
            aria-hidden="true"
          />
          <span className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5">
            {HEADLINES[family]
              .filter(name => row[name] !== undefined && row[name] !== null)
              .map((name, index) => (
                <span key={name} className="inline-flex items-center gap-1.5">
                  {index > 0 && (
                    <span aria-hidden="true" className="text-muted-foreground">
                      ·
                    </span>
                  )}
                  <span className="sr-only">{fieldLabel(t, name)} :</span>
                  <InlineValue name={name} value={row[name] ?? null} />
                </span>
              ))}
          </span>
        </summary>
        {open && (
          <div className="border-t px-2.5 py-2">
            <FactList facts={row} />
          </div>
        )}
      </details>
    </li>
  );
}

function RecordedSection({ family, section }: { family: Family; section: RunHistory['calls'] }) {
  const { t, i18n } = useTranslation();
  // Closed means unmounted: a family's rows are drawn once the reader opens it.
  const [open, setOpen] = useState(false);
  return (
    <details
      onToggle={event => setOpen(event.currentTarget.open)}
      className="group/section border-t pt-1"
    >
      <summary className="flex min-h-9 cursor-pointer list-none items-center gap-1.5 rounded-lg text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
        <ChevronRight
          className="h-3.5 w-3.5 shrink-0 text-primary transition-transform group-open/section:rotate-90"
          aria-hidden="true"
        />
        {t(key + family)}
        <span className="font-normal text-muted-foreground tabular-nums">
          · {formatCount(section.total, i18n.language)}
        </span>
      </summary>
      {section.truncated && (
        <p className="mb-2 text-xs text-warning">
          {t(key + 'cut', {
            shown: formatCount(section.rows.length, i18n.language),
            total: formatCount(section.total, i18n.language),
          })}
        </p>
      )}
      {open && (
        <ol className="max-h-96 space-y-1.5 overflow-y-auto pb-2">
          {section.rows.map((row, index) => (
            <RecordRow key={String(row.id ?? index)} family={family} row={row} />
          ))}
        </ol>
      )}
    </details>
  );
}

/** The bill's own breakdown, read only once opened (closed means unmounted). */
function BillingDetail({ billing }: { billing: Row }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <details
      onToggle={event => setOpen(event.currentTarget.open)}
      className="group/billing border-t pt-1"
    >
      <summary className="flex min-h-9 cursor-pointer list-none items-center gap-1.5 rounded-lg text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
        <ChevronRight
          className="h-3.5 w-3.5 shrink-0 text-primary transition-transform group-open/billing:rotate-90"
          aria-hidden="true"
        />
        {t(key + 'billingDetail')}
      </summary>
      {open && (
        <div className="pb-2">
          <FactList facts={billing} />
        </div>
      )}
    </details>
  );
}

/** One explicit read owner, keyed by run. A re-read keeps previous facts and focus in place. */
export function RecordedFacts({
  runId,
  readRun,
  enabled,
}: {
  runId: string;
  readRun: ReadRun;
  enabled: boolean;
}) {
  const { t, i18n } = useTranslation();
  const date = useObservationDate();
  const [history, setHistory] = useState<RunHistory | null>(null);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState(false);
  const active = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      active.current?.abort();
    },
    []
  );
  const read = async () => {
    if (!enabled || reading) return;
    active.current?.abort();
    const request = new AbortController();
    active.current = request;
    setReading(true);
    setError(false);
    try {
      const result = await readRun(runId, request.signal);
      if (!request.signal.aborted) setHistory(result);
    } catch {
      if (!request.signal.aborted) setError(true);
    } finally {
      if (!request.signal.aborted) setReading(false);
    }
  };
  const cost = billedAmount(history?.billing?.billed_cost_eur);
  return (
    <section
      className="space-y-2.5 rounded-surface border bg-card px-3 py-2.5"
      aria-busy={reading}
      aria-label={t(key + 'recorded')}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          <Database className="h-4 w-4 text-primary" aria-hidden="true" />
          {t(key + 'recorded')}
        </h3>
        <Button
          variant="outline"
          size="sm"
          aria-disabled={!enabled || reading}
          onClick={() => void read()}
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          {t(key + (history ? 'refreshRecords' : 'readRecords'))}
        </Button>
      </div>
      <p className="text-px-11 leading-relaxed text-muted-foreground">{t(key + 'recordedHelp')}</p>
      {error && (
        <p role="alert" className="text-xs text-destructive">
          {t(key + 'readError')}
        </p>
      )}
      {history && (
        <>
          <div className="flex items-baseline justify-between gap-2 rounded-lg border bg-background px-3 py-2">
            <span className="text-xs text-muted-foreground">{t(key + 'billed')}</span>
            <strong className="text-base tabular-nums">
              {cost !== null ? formatCost(cost, i18n.language) : t(key + 'unknown')}
            </strong>
          </div>
          <p className="text-px-11 text-muted-foreground">
            {t(key + 'readAt', { time: date(history.read_at) })}
          </p>
          {history.billing && <BillingDetail billing={history.billing} />}
          {FAMILIES.map(family => (
            <RecordedSection key={family} family={family} section={history[family]} />
          ))}
        </>
      )}
    </section>
  );
}
