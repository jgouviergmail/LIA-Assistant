'use client';

/**
 * Where the « Média » section's data comes from: TMDB's mark and notice, and JustWatch for
 * the streaming offers.
 *
 * TMDB's API terms ask for the notice and its logo, and its FAQ places them in an
 * application's « Credits » type section: they stand here, once, and no longer close the
 * Media page's panels (owner, 2026-12-01). The logo is TMDB's own file, vendored unchanged.
 */

import { FormSection } from '@/components/ui/form-section';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Info } from '@/lib/icons';
import { TMDB_HOME, TMDB_LOGO } from '@/lib/media/links';
import { ExternalLinkText } from '../ExternalLinkText';

export function MediaCredits({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <FormSection icon={Info} title={t('media.settings.credits_title')} surface="nested">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted-foreground">
        <a
          href={TMDB_HOME}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex shrink-0 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {/* eslint-disable-next-line @next/next/no-img-element -- unchanged vendored provider attribution mark */}
          <img src={TMDB_LOGO} alt={t('media.cinema.attribution_link')} className="h-3 w-auto" />
          <span className="sr-only">{t('media.opens_new_tab')}</span>
        </a>
        <span className="min-w-0">{t('media.cinema.attribution')}</span>
        <ExternalLinkText href="https://www.justwatch.com/">
          {t('media.stream.attribution')}
        </ExternalLinkText>
      </div>
    </FormSection>
  );
}
