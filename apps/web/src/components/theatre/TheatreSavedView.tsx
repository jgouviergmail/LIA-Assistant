'use client';

import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { useTrainingOutcomes } from '@/hooks/useTrainingOutcomes';
import type { TheatreController } from '@/hooks/useTheatre';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TheatrePreparationSeed } from '@/types/training';
import { TheatreSavedCard } from './TheatreSavedCard';

export function TheatreSavedView({
  identity,
  theatre,
  lng,
  onContinue,
  onRemoved,
}: {
  identity: string;
  theatre: TheatreController;
  lng: Language;
  onContinue: (seed: TheatrePreparationSeed) => void;
  onRemoved: () => void;
}) {
  const { t } = useTranslation(lng);
  const outcomes = useTrainingOutcomes(theatre, { kind: 'saved', id: identity });
  return (
    <div className="space-y-4" aria-busy={outcomes.query.loading || outcomes.query.refreshing}>
      {outcomes.query.data === undefined && !outcomes.query.error && (
        <>
          <LoadingAnnouncement />
          <Skeleton className="h-64 w-full" />
        </>
      )}
      {outcomes.query.error && (
        <div role="alert" className="space-y-3">
          <p>{t('theatre.read_error')}</p>
          <Button variant="outline" onClick={() => void outcomes.query.refetch()}>
            {t('theatre.refresh')}
          </Button>
        </div>
      )}
      {outcomes.saved && (
        <TheatreSavedCard
          saved={outcomes.saved}
          outcomes={outcomes}
          theatre={theatre}
          lng={lng}
          onContinue={onContinue}
          onRemoved={onRemoved}
        />
      )}
    </div>
  );
}
