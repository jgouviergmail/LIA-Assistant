'use client';

/**
 * The sources a person follows: one panel, its count and its « Add » in the section's bar,
 * each source a row saying where it stands.
 */

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { SectionToolbar } from '@/components/settings/SectionToolbar';
import { EmptyState } from '@/components/ui/empty-state';
import { FormSection } from '@/components/ui/form-section';
import { Skeleton } from '@/components/ui/skeleton';
import { ReadFailure } from '@/components/ui/read-failure';
import type { useNewsSources } from '@/hooks/useNews';
import { Globe, Plus } from '@/lib/icons';
import type { NewsLimits, NewsSource } from '@/types/news';
import { NewsSourceDiscovery } from './NewsSourceDiscovery';
import { NewsSourceRow } from './NewsSourceRow';
import { NewsSourceEditor } from './NewsSourceEditor';

/** Where the keyboard goes when a row leaves: the panel's own toolbar. */
const SOURCES_PANEL = 'news-sources-panel';

function focusPanel() {
  document.getElementById(SOURCES_PANEL)?.focus();
}

export function NewsSources({
  limits,
  open,
  sources,
}: {
  limits: NewsLimits;
  open: boolean;
  sources: ReturnType<typeof useNewsSources>;
}) {
  const { t } = useTranslation();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<NewsSource | null>(null);
  const [replacing, setReplacing] = useState<NewsSource | null>(null);
  return (
    <FormSection icon={Globe} title={t('news.sources.title')} surface="nested">
      <div
        id={SOURCES_PANEL}
        tabIndex={-1}
        className="space-y-3 focus-visible:outline-none"
        aria-busy={sources.refreshing}
      >
        {open ? (
          <SectionToolbar
            count={
              sources.data
                ? t('news.sources.count', { count: sources.data.length, max: limits.sources })
                : undefined
            }
            primary={{
              key: 'add',
              label: t('news.sources.add'),
              icon: Plus,
              onSelect: () => setAdding(true),
              disabled: !sources.data || sources.data.length >= limits.sources,
            }}
            menuLabel={t('news.sources.actions')}
          />
        ) : null}
        <ReadFailure
          reads={[sources]}
          message={t('news.errors.read_failed')}
          retryLabel={t('common.retry')}
          onRecovered={focusPanel}
        />
        {sources.loading && !sources.data ? <Skeleton className="h-24 w-full" /> : null}
        {sources.data?.length === 0 ? (
          <EmptyState icon={Globe} description={t('news.sources.empty')} />
        ) : null}
        {sources.data && sources.data.length > 0 ? (
          <ul className="space-y-2">
            {sources.data.map(source => (
              <li key={source.id}>
                <NewsSourceRow
                  source={source}
                  open={open}
                  onEdit={() => setEditing(source)}
                  onReplace={() => setReplacing(source)}
                  onRefused={sources.refetchVerified}
                  onRemoved={focusPanel}
                />
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      {adding ? <NewsSourceDiscovery limits={limits} onClose={() => setAdding(false)} /> : null}
      {replacing ? (
        <NewsSourceDiscovery
          limits={limits}
          replace={replacing}
          onClose={() => setReplacing(null)}
        />
      ) : null}
      {editing ? (
        <NewsSourceEditor
          source={editing}
          latest={sources.data?.find(source => source.id === editing.id)}
          limits={limits}
          onClose={() => setEditing(null)}
          onRefresh={sources.refetchVerified}
        />
      ) : null}
    </FormSection>
  );
}
