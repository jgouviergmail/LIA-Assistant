'use client';

/**
 * What News cost its reader today, at the foot of the page: the day's lines by function,
 * and beside each thing News does on its own the switch that stops it (owner, 2026-12-02).
 * The switches are the settings' own, written by the settings' one writer: a choice made
 * here is the choice the settings show.
 */

import { useTranslation } from 'react-i18next';
import { UsageTodayPanel, type UsageControl } from '@/components/usage/UsageTodayPanel';
import type { useNewsPreferences } from '@/hooks/useNews';
import { useUsageToday } from '@/hooks/useUsageToday';
import type { Language } from '@/i18n/settings';
import { settingsSectionHref } from '@/lib/settings-sections';
import type { NewsPreferences } from '@/types/news';
import { useNewsPreferencesWriter } from './settings/use-news-preferences-writer';

/** The function each automatic choice of the settings switches. */
const SWITCHES = {
  digest: 'digest_enabled',
  classify: 'topics_enabled',
  group: 'grouping_enabled',
  categories: 'categories_enabled',
} as const satisfies Record<string, keyof NewsPreferences>;

export function NewsUsageToday({
  lng,
  preferences,
}: {
  lng: Language;
  /** Read by the page: the switches show and write these same choices. */
  preferences: ReturnType<typeof useNewsPreferences>;
}) {
  const { t } = useTranslation();
  const read = useUsageToday('news', true);
  const writer = useNewsPreferencesWriter(preferences, 'news.settings.save_failed');
  const shown = writer.shown;
  const controls: Partial<Record<string, UsageControl>> = {};
  if (shown) {
    for (const [feature, field] of Object.entries(SWITCHES)) {
      controls[feature] = {
        checked: shown[field],
        busy: writer.isSaving(field),
        onChange: on => writer.change({ [field]: on }),
      };
    }
  }
  return (
    <UsageTodayPanel
      read={read}
      lng={lng}
      featureLabel={feature => t(`news.usage.features.${feature}`)}
      controls={controls}
      settingsHref={settingsSectionHref(lng, 'news')}
      note={<p className="text-xs text-muted-foreground">{t('news.usage.note')}</p>}
    />
  );
}
