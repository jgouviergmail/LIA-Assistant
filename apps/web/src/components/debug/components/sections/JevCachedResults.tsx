'use client';

import { useState } from 'react';
import { Cpu } from '@/lib/icons';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { isClassificationCacheReceipt, type ObservationEvent } from '../../contract';
import { FactList } from '../../FactList';
import { isFactRecord } from '../../facts';
import { useObservationDate } from '../../hooks/useObservationDate';

const prefix = 'chat.debug_panel.jev.';

export function cachedClassifications(events: readonly ObservationEvent[]) {
  return events.filter(
    event => isClassificationCacheReceipt(event) && event.data.source === 'cache'
  );
}

/** Reads the panel's existing stream; a cached result is never a new native call. */
export function JevCachedResults({
  cached,
  lng,
}: {
  cached: readonly ObservationEvent[];
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  if (!cached.length) return null;
  return (
    <section className="space-y-3 border-t pt-4">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        <Cpu className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {t(prefix + 'cachedResults', { count: cached.length })}
      </h3>
      <p className="text-xs text-muted-foreground">{t(prefix + 'cacheHelp')}</p>
      <ol className="space-y-2">
        {cached.map(event => (
          <CachedResult key={event.event_id} event={event} lng={lng} />
        ))}
      </ol>
    </section>
  );
}

function CachedResult({ event, lng }: { event: ObservationEvent; lng: Language }) {
  const { t } = useTranslation(lng);
  const date = useObservationDate();
  const [open, setOpen] = useState(false);
  const restored = event.data.archived === true;
  const name =
    typeof event.data.name === 'string' && event.data.name
      ? event.data.name
      : t(prefix + 'unnamedItem');
  const result = isFactRecord(event.data.result) ? event.data.result : {};
  const category = typeof result.category === 'string' ? result.category : 'unknown';
  return (
    <li className="min-w-0 space-y-2 rounded-lg border bg-card px-3 py-2.5 text-xs [overflow-wrap:anywhere]">
      {!restored && (
        <>
          <p className="font-semibold">{name}</p>
          <p>
            {t(prefix + 'cachedCategory', {
              category: t(prefix + 'categories.' + category, { defaultValue: category }),
            })}
          </p>
        </>
      )}
      <p className="text-muted-foreground">
        <time dateTime={event.observed_at}>{date(event.observed_at)}</time>
        {' · '}
        <span>{t(prefix + 'noNewCharge')}</span>
      </p>
      {restored ? (
        <p className="text-muted-foreground">
          {t('chat.debug_panel.observation.capture.archived')}
        </p>
      ) : (
        event.availability !== 'observed' && (
          <p className="text-warning">{t('chat.debug_panel.observation.partialEvent')}</p>
        )
      )}
      {!restored && (
        <details onToggle={toggle => setOpen(toggle.currentTarget.open)}>
          <summary className="min-h-8 cursor-pointer rounded-lg py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            {t(prefix + 'cacheDetails')}
          </summary>
          {open && (
            <div className="mt-2 border-t pt-2">
              <FactList
                facts={{ ...result, input: event.data.input ?? null, run_id: event.run_id }}
              />
            </div>
          )}
        </details>
      )}
    </li>
  );
}
