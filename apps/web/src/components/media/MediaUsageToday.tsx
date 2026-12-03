'use client';

/**
 * What Media's AI cost its reader today, at the foot of the page (owner, 2026-12-02).
 * Media asks a model only on a gesture: there is nothing automatic to switch here, so the
 * block says so and leads to the section's settings.
 */

import { useTranslation } from 'react-i18next';
import { UsageTodayPanel } from '@/components/usage/UsageTodayPanel';
import { useUsageToday } from '@/hooks/useUsageToday';
import { languageOf } from '@/i18n/settings';
import { settingsSectionHref } from '@/lib/settings-sections';

export function MediaUsageToday() {
  const { t, i18n } = useTranslation();
  const lng = languageOf(i18n.language);
  const read = useUsageToday('media', true);
  return (
    <UsageTodayPanel
      read={read}
      lng={lng}
      featureLabel={feature => t(`media.usage.features.${feature}`)}
      settingsHref={settingsSectionHref(lng, 'media')}
      note={<p className="text-xs text-muted-foreground">{t('media.usage.note')}</p>}
    />
  );
}
