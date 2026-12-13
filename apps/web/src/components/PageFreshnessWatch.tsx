'use client';

import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

import { checkPageFreshness, onStalePage, reloadPage } from '@/lib/page-freshness';

/** One notice per page, whatever finds it stale and however many times. */
const STALE_PAGE_NOTICE = 'stale-page';

/**
 * A page behind its server says so, and offers the reload.
 *
 * It asks when the person comes back to the tab (a page left open overnight is
 * told before it meets an answer it cannot read) and is told by the read door
 * when an answer is refused. The notice stays until it is answered, and the
 * reload is the person's click alone: one nobody asked for would cost what was
 * being typed.
 */
export function PageFreshnessWatch(): null {
  const { t } = useTranslation();

  useEffect(() => {
    const stopListening = onStalePage(() => {
      toast(t('page_freshness.title'), {
        id: STALE_PAGE_NOTICE,
        description: t('page_freshness.description'),
        duration: Infinity,
        action: { label: t('page_freshness.reload'), onClick: reloadPage },
      });
    });
    const askOnReturn = () => {
      if (document.visibilityState === 'visible') void checkPageFreshness();
    };
    document.addEventListener('visibilitychange', askOnReturn);
    return () => {
      stopListening();
      document.removeEventListener('visibilitychange', askOnReturn);
    };
  }, [t]);

  return null;
}
