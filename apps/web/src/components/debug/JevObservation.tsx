'use client';

import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { languageOf } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import type { useJevObservation } from './hooks/useJevObservation';
import { JevFeed } from './components/sections/JevDebugSection';
import { observationKey as key } from './FactValues';
import type { ObservationEvent } from './contract';

/** Reading this view never starts another capture or discards the chat's in-memory trace. */
export function JevObservation({
  observation,
  events,
  className,
}: {
  observation: ReturnType<typeof useJevObservation>;
  events?: readonly ObservationEvent[];
  className?: string;
}) {
  const { t, i18n } = useTranslation();
  const { status, retry } = observation;
  return (
    <div className={cn('space-y-3 p-4', className)}>
      <p role="status" className="text-sm font-medium">
        {t(key + (status === 'refused' ? 'unavailable' : status))}
      </p>
      {(status === 'observing' || status === 'refused') && (
        <JevFeed
          lng={languageOf(i18n.language)}
          query={observation.query}
          events={events}
          live={observation.live}
          retryAccess={status === 'refused' ? retry : undefined}
        />
      )}
      {status === 'unavailable' && (
        <Button variant="outline" className="min-h-10" onClick={retry}>
          {t('common.retry')}
        </Button>
      )}
    </div>
  );
}
