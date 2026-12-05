'use client';

import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, Fingerprint } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { Badge } from '@/components/ui/badge';
import { lifecycleTone, type BadgeTone } from '@/lib/status-tone';
import type { ObservationEvent } from './contract';
import { observedStatus, type DisplayStatus } from './outcomes';
import { FactList } from './FactList';
import { observationKey } from './FactValues';
import { formatDuration } from './format';
import { GROUP_ICONS } from './glyphs';
import { factSections } from './journey';
import { useObservationDate } from './hooks/useObservationDate';

/**
 * A captured status's tone. Grey stays for what did not act (not used, no result,
 * unknown); a live or observed fact takes the theme's, a doubt the warning's.
 */
const STATUS_TONES: Record<DisplayStatus, BadgeTone> = {
  running: lifecycleTone('running'),
  waiting: lifecycleTone('waiting'),
  completed: lifecycleTone('completed'),
  success: lifecycleTone('succeeded'),
  error: lifecycleTone('error'),
  cancelled: 'secondary',
  not_used: 'secondary',
  empty: 'secondary',
  unknown: 'secondary',
  incomplete: 'warning',
  unavailable: 'warning',
  observed: 'info',
};

export function ObservationStatus({ status }: { status: DisplayStatus }) {
  const { t } = useTranslation();
  return (
    <Badge variant={STATUS_TONES[status]} size="sm" className="shrink-0">
      {t(observationKey + 'statuses.' + status)}
    </Badge>
  );
}

/** One captured fact as the wire carried it: its coordinates, then its readable contents. */
export function ObservationRow({
  event,
  outcome = observedStatus(event),
}: {
  event: ObservationEvent;
  outcome?: DisplayStatus;
}) {
  const { t, i18n } = useTranslation();
  const date = useObservationDate();
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <li className="min-w-0 rounded-lg border bg-card">
      <button
        type="button"
        className="flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen(!open)}
      >
        <ChevronDown
          aria-hidden="true"
          className={cn(
            'mt-0.5 h-3.5 w-3.5 shrink-0 text-primary transition-transform',
            !open && '-rotate-90'
          )}
        />
        <span className="min-w-0 flex-1">
          <code className="block font-mono text-xs font-medium [overflow-wrap:anywhere]">
            {event.phase}
          </code>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-px-11 text-muted-foreground tabular-nums">
            <span>{t(observationKey + 'kinds.' + event.kind)}</span>
            <span aria-hidden="true">·</span>
            <time dateTime={event.observed_at}>{date(event.observed_at, true)}</time>
            {event.elapsed_ms !== null && (
              <>
                <span aria-hidden="true">·</span>
                <span>{formatDuration(event.elapsed_ms, i18n.language)}</span>
              </>
            )}
          </span>
        </span>
        <ObservationStatus status={outcome} />
      </button>
      {open && (
        <div id={id} className="space-y-3 border-t px-2.5 py-2.5">
          {factSections(event.data).map(section => {
            const SectionIcon = GROUP_ICONS[section.kind];
            return (
              <section key={section.kind} className="min-w-0 space-y-2">
                <h4 className="flex items-center gap-1.5 text-xs font-semibold">
                  <SectionIcon className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                  {t(observationKey + 'overview.' + section.kind)}
                </h4>
                <FactList facts={section.facts} />
              </section>
            );
          })}
          <section className="min-w-0 space-y-2 border-t pt-2.5">
            <h4 className="flex items-center gap-1.5 text-xs font-semibold">
              <Fingerprint className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
              {t(observationKey + 'coordinates')}
            </h4>
            <FactList
              facts={{
                observed_at: event.observed_at,
                capture: t(observationKey + 'availability.' + event.availability),
                producer_id: event.producer_id,
                sequence: event.sequence,
                operation_id: event.operation_id,
                parent_id: event.parent_id,
                stream_id: event.stream_id,
              }}
            />
          </section>
        </div>
      )}
    </li>
  );
}
