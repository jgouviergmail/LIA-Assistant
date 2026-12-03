'use client';

/**
 * The subjects a person follows: one panel, its count and its « Add » in the section's bar,
 * each subject a row saying what it catches.
 */

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { SectionToolbar } from '@/components/settings/SectionToolbar';
import { Badge } from '@/components/ui/badge';
import { EmptyState } from '@/components/ui/empty-state';
import { FormSection } from '@/components/ui/form-section';
import { Skeleton } from '@/components/ui/skeleton';
import { RowActions } from '@/components/ui/row-actions';
import { ReadFailure } from '@/components/ui/read-failure';
import { useConfirm } from '@/components/ui/use-confirm';
import { useNewsTopics } from '@/hooks/useNews';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import { Tags, Plus, Pencil, Trash2 } from '@/lib/icons';
import type { NewsLimits, NewsSource, NewsTopic } from '@/types/news';
import { NewsError } from '../NewsError';
import { NewsTopicEditor } from './NewsTopicEditor';

/** Where the keyboard goes when a row leaves: the panel itself. */
const TOPICS_PANEL = 'news-topics-panel';

function focusPanel() {
  document.getElementById(TOPICS_PANEL)?.focus();
}

export function NewsTopics({
  limits,
  sources,
  sourcesReady,
}: {
  limits: NewsLimits;
  sources: NewsSource[];
  sourcesReady: boolean;
}) {
  const { t } = useTranslation();
  const topics = useNewsTopics();
  const [editor, setEditor] = useState<{ topic?: NewsTopic } | null>(null);
  const remove = useNewsMutation<never, void>('DELETE');
  const { confirm, confirmDialog } = useConfirm();
  const discard = async (topic: NewsTopic) => {
    if (
      !(await confirm({
        title: t('news.topics.remove', { name: topic.rules.label }),
        description: t('news.topics.remove_help'),
      }))
    )
      return;
    const result = await remove.run(`/news/topics/${topic.id}`, undefined, {
      params: { expected_version: topic.version },
    });
    if (result) focusPanel();
    else await topics.refetchVerified();
  };
  return (
    <FormSection icon={Tags} title={t('news.topics.title')} surface="nested">
      <div
        id={TOPICS_PANEL}
        tabIndex={-1}
        className="space-y-3 focus-visible:outline-none"
        aria-busy={topics.refreshing}
      >
        <p className="text-sm text-muted-foreground">{t('news.topics.help')}</p>
        <SectionToolbar
          count={
            topics.data
              ? t('news.topics.count', { count: topics.data.length, max: limits.topics })
              : undefined
          }
          primary={{
            key: 'add',
            label: t('news.topics.add'),
            icon: Plus,
            onSelect: () => setEditor({}),
            disabled: !topics.data || !sourcesReady || topics.data.length >= limits.topics,
          }}
          menuLabel={t('news.topics.actions')}
        />
        <ReadFailure
          reads={[topics]}
          message={t('news.errors.read_failed')}
          retryLabel={t('common.retry')}
          onRecovered={focusPanel}
        />
        <NewsError error={remove.error} />
        {topics.loading && !topics.data ? <Skeleton className="h-24 w-full" /> : null}
        {topics.data?.length === 0 ? (
          <EmptyState icon={Tags} description={t('news.topics.empty')} />
        ) : null}
        {topics.data && topics.data.length > 0 ? (
          <ul className="space-y-2">
            {topics.data.map(topic => (
              <li key={topic.id} className="space-y-1.5 rounded-lg border bg-card p-3">
                <div className="flex items-start justify-between gap-2">
                  <p className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="min-w-0 break-words font-medium [overflow-wrap:anywhere]">
                      {topic.rules.label}
                    </span>
                    <Badge variant={topic.rules.enabled ? 'success' : 'secondary'} size="sm">
                      {t(topic.rules.enabled ? 'news.topics.active' : 'news.topics.inactive')}
                    </Badge>
                  </p>
                  <RowActions
                    menuLabel={t('news.topics.row_actions', { name: topic.rules.label })}
                    actions={[
                      {
                        key: 'edit',
                        label: t('news.topics.edit', { name: topic.rules.label }),
                        icon: Pencil,
                        onSelect: () => setEditor({ topic }),
                        disabled: !sourcesReady,
                      },
                      {
                        key: 'delete',
                        label: t('news.topics.remove', { name: topic.rules.label }),
                        icon: Trash2,
                        tone: 'destructive',
                        loading: remove.loading,
                        onSelect: () => void discard(topic),
                      },
                    ]}
                  />
                </div>
                <p className="break-words text-xs text-muted-foreground [overflow-wrap:anywhere]">
                  {t('news.topics.included', {
                    terms: topic.rules.include.join(', ') || t('news.topics.all_terms'),
                  })}
                </p>
                {topic.rules.exclude.length > 0 ? (
                  <p className="break-words text-xs text-muted-foreground [overflow-wrap:anywhere]">
                    {t('news.topics.excluded', { terms: topic.rules.exclude.join(', ') })}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      {editor ? (
        <NewsTopicEditor
          topic={editor.topic}
          latest={topics.data?.find(topic => topic.id === editor.topic?.id)}
          limits={limits}
          sources={sources}
          onClose={() => setEditor(null)}
          onRefresh={topics.refetchVerified}
        />
      ) : null}
      {confirmDialog}
    </FormSection>
  );
}
