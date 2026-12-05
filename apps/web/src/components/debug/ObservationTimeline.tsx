'use client';

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Activity, Filter } from '@/lib/icons';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import { LeavingButton } from '@/components/ui/leaving-button';
import { NativeSelect } from '@/components/ui/native-select';
import type { ObservationEvent } from './contract';
import { observationKey as key } from './FactValues';
import { formatCount, formatDuration } from './format';
import { ObservationRow, ObservationStatus } from './ObservationFacts';
import type { InvocationTimeline, runTimeline } from './timeline';

const PAGE = 60;
const families = [
  'all',
  'invocation',
  'node',
  'tool',
  'llm',
  'extraction',
  'snapshot',
  'summary',
  'gap',
] as const;

/** Keep the DOM bounded too. Expansion is explicit and never scrolls or steals focus. */
export function ObservationTimeline({
  segment,
  index,
}: {
  segment: InvocationTimeline;
  index: number;
}) {
  const { t, i18n } = useTranslation();
  const [limit, setLimit] = useState(PAGE);
  return (
    <section className="min-w-0 space-y-2" aria-label={t(key + 'invocation', { index })}>
      <header className="flex flex-wrap items-center justify-between gap-2 border-b pb-1.5">
        <h3 className="flex items-center gap-2 text-xs font-semibold">
          <Activity className="h-4 w-4 text-primary" aria-hidden="true" />
          {t(key + 'invocation', { index })}
        </h3>
        <span className="flex items-center gap-2">
          <span className="text-px-11 text-muted-foreground tabular-nums">
            {segment.elapsedMs === null
              ? t(key + 'durationUnknown')
              : formatDuration(segment.elapsedMs, i18n.language)}
          </span>
          <ObservationStatus status={segment.status} />
        </span>
      </header>
      <p className="break-all font-mono text-px-10 text-muted-foreground">{segment.streamId}</p>
      <ol className="space-y-1.5">
        {segment.events.slice(0, limit).map(event => (
          <ObservationRow
            key={event.event_id}
            event={event}
            outcome={segment.outcomes.get(event.event_id)}
          />
        ))}
      </ol>
      {segment.events.length > limit && (
        <LeavingButton
          variant="outline"
          className="min-h-10 w-full"
          onClick={() => setLimit(value => value + PAGE)}
        >
          {t(key + 'moreEvents', {
            count: segment.events.length - limit,
            formatted: formatCount(segment.events.length - limit, i18n.language),
          })}
        </LeavingButton>
      )}
    </section>
  );
}

/** Every captured fact in arrival order, by invocation, with local filters. */
export function TechnicalEvents({ timeline }: { timeline: ReturnType<typeof runTimeline> }) {
  const { t, i18n } = useTranslation();
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState<string>('all');
  const needle = query.trim().toLocaleLowerCase(i18n.language);
  const matches = (event: ObservationEvent) =>
    (kind === 'all' || event.kind === kind) &&
    [
      event.phase,
      event.operation_id ?? '',
      event.status,
      t(key + 'kinds.' + event.kind),
      t(key + 'statuses.' + event.status),
    ]
      .join(' ')
      .toLocaleLowerCase(i18n.language)
      .includes(needle);
  const shown = timeline.events.filter(matches).length;
  return (
    <div className="space-y-3">
      <details className="rounded-lg border bg-card px-3">
        <summary className="flex min-h-10 cursor-pointer items-center gap-2 rounded-lg text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <Filter className="h-4 w-4 text-primary" aria-hidden="true" />
          <span>{t(key + 'filter')}</span>
          <span className="text-xs text-muted-foreground tabular-nums">
            {formatCount(shown, i18n.language)} /{' '}
            {formatCount(timeline.events.length, i18n.language)}
          </span>
        </summary>
        <div className="space-y-2 pb-3">
          <Input
            type="search"
            label={t(key + 'filter')}
            value={query}
            onChange={event => setQuery(event.target.value)}
            className="text-base sm:text-sm"
          />
          <NativeSelect
            aria-label={t(key + 'family')}
            value={kind}
            onChange={event => setKind(event.target.value)}
          >
            {families.map(family => (
              <option key={family} value={family}>
                {t(key + 'kinds.' + family)}
              </option>
            ))}
          </NativeSelect>
        </div>
      </details>
      <div className="space-y-4">
        {timeline.segments.map((segment, index) => {
          const events = segment.events.filter(matches);
          return events.length ? (
            <ObservationTimeline
              key={segment.streamId}
              segment={{ ...segment, events }}
              index={index + 1}
            />
          ) : null;
        })}
      </div>
      {shown === 0 && <EmptyState reason="no-match" description={t(key + 'noMatches')} />}
    </div>
  );
}
