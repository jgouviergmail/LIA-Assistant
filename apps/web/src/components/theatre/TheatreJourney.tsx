'use client';

import { JourneySteps } from '@/components/ui/journey-steps';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

/** Only the current moment asks the person to act. */
export function TheatreJourney({ step, lng }: { step: 0 | 1 | 2; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <JourneySteps
      label={t('theatre.journey')}
      current={step}
      steps={[t('theatre.steps.prepare'), t('theatre.steps.rehearse'), t('theatre.steps.review')]}
    />
  );
}
