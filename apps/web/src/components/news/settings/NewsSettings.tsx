'use client';

/**
 * NewsSettings — the person's choices for the « News » section: when their sources are
 * read, the sources and the subjects themselves, what the articles are filed under and the
 * advertising set aside, what LIA writes from the feed and the day's allowance, and how long
 * articles are kept.
 *
 * A RECORD (ADR-280): the section shows whatever the operator's switch says; switched off,
 * the choices stay readable and the section says why. Laid out as every settings section is
 * — titled panels, one question each — and every choice is saved at once with the field it
 * changes, shown at once, and put back and said when it is refused
 * (`useNewsPreferencesWriter`); a save never unmounts the form. Sources and subjects are
 * records of their own, each written by its own dialog.
 */

import { SettingsSection } from '@/components/settings/SettingsSection';
import { InfoBox } from '@/components/ui/info-box';
import { ReadFailure } from '@/components/ui/read-failure';
import { Skeleton } from '@/components/ui/skeleton';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { useNewsLimits, useNewsPreferences, useNewsSources } from '@/hooks/useNews';
import { useTranslation } from '@/i18n/client';
import { Newspaper } from '@/lib/icons';
import { newsAvailable, newsAiAvailable } from '@/lib/news/availability';
import type { BaseSettingsProps } from '@/types/settings';
import {
  NEWS_SETTINGS_FIRST_FIELD,
  NewsAssistFields,
  NewsCollectionFields,
  NewsLabelFields,
  NewsRetentionFields,
} from './NewsPreferenceFields';
import { NewsSources } from './NewsSources';
import { NewsTopics } from './NewsTopics';
import { useNewsPreferencesWriter } from './use-news-preferences-writer';

function focusFirst() {
  document.getElementById(NEWS_SETTINGS_FIRST_FIELD)?.focus();
}

function NewsSettingsContent({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const preferences = useNewsPreferences();
  const limits = useNewsLimits();
  const sources = useNewsSources();
  const writer = useNewsPreferencesWriter(preferences, 'news.settings.save_failed');
  const open = newsAvailable(config);
  const shown = writer.shown;
  return (
    <SettingsSection
      value="news"
      icon={Newspaper}
      title={t('news.settings.title')}
      description={t('news.settings.description')}
    >
      <ReadFailure
        reads={shown && limits.data ? [] : [preferences, limits]}
        message={t('news.errors.read_failed')}
        retryLabel={t('common.retry')}
        onRecovered={focusFirst}
      />
      {shown && limits.data ? (
        <div className="space-y-4" aria-busy={writer.saving}>
          {open ? null : (
            <InfoBox variant="warning" role="status" className="text-sm">
              {t('news.settings.unavailable')}
            </InfoBox>
          )}
          <NewsCollectionFields
            shown={shown}
            limits={limits.data}
            isSaving={writer.isSaving}
            onChange={writer.change}
          />
          <NewsSources limits={limits.data} open={open} sources={sources} />
          <NewsTopics
            limits={{ ...limits.data, topics: shown.topics_max }}
            sources={sources.data ?? []}
            sourcesReady={!!sources.data}
          />
          <NewsLabelFields
            shown={shown}
            limits={limits.data}
            isSaving={writer.isSaving}
            onChange={writer.change}
          />
          <NewsAssistFields
            shown={shown}
            limits={limits.data}
            isSaving={writer.isSaving}
            aiOpen={newsAiAvailable(config)}
            onChange={writer.change}
          />
          <NewsRetentionFields shown={shown} limits={limits.data} onChange={writer.change} />
        </div>
      ) : !preferences.error && !limits.error ? (
        <>
          <LoadingAnnouncement />
          <div className="space-y-4" aria-hidden="true">
            <Skeleton className="h-40 w-full" />
            <Skeleton className="h-48 w-full" />
          </div>
        </>
      ) : null}
    </SettingsSection>
  );
}

/** Forms and their pending callbacks belong to one account; re-entry starts clean. */
export function NewsSettings(props: BaseSettingsProps) {
  const { user } = useAuth();
  return <NewsSettingsContent key={user?.id} {...props} />;
}
