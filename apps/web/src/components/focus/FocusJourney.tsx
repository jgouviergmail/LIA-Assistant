'use client';

import { JourneySteps } from '@/components/ui/journey-steps';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

/** Only the current moment asks the person to act. */
export function FocusJourney({ step, lng }: { step: 0 | 1 | 2; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <JourneySteps
      label={t('focus.journey')}
      current={step}
      steps={[t('focus.steps.prepare'), t('focus.steps.concentrate'), t('focus.steps.reflect')]}
    />
  );
}
