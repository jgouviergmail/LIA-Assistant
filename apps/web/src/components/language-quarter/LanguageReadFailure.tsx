'use client';

import { ReadFailure, type ReadFailureSource } from '@/components/ui/read-failure';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

/** A read the quarter depends on, read again as one when it failed. */
export type QuarterRead = ReadFailureSource;

/**
 * A read that failed is said, with one way to read every failed one again. The alert stays while
 * they are read again, its button busy and never removed under the focus; once every read
 * answered, the focus goes where the page starts. A read that fails again keeps the alert, and
 * the focus where it was.
 */
export function LanguageReadFailure({
  reads,
  lng,
  onRecovered,
}: {
  reads: QuarterRead[];
  lng: Language;
  onRecovered: () => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <ReadFailure
      reads={reads}
      message={t('languageQuarter.errors.read')}
      retryLabel={t('languageQuarter.errors.retry')}
      onRecovered={onRecovered}
    />
  );
}
