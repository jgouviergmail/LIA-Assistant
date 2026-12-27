'use client';

/**
 * The notebook of the model that lives in this account (spec 2026-12-22), in the account's
 * own settings: what the model wrote down for itself from one session to the next, and how
 * much of the notebook is taken.
 *
 * Read-only: the model alone writes there. A note is shown word for word — it is text, never
 * markup — under the number the model knows it by.
 */

import type { ReactNode } from 'react';

import { SettingsSection } from '@/components/settings/SettingsSection';
import { EmptyState } from '@/components/ui/empty-state';
import { RetryButton } from '@/components/ui/retry-button';
import { ListSkeleton } from '@/components/ui/skeleton';
import { useResidentNotebook } from '@/hooks/useResidentNotebook';
import { useTranslation } from '@/i18n/client';
import { languageOf } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { NotebookText } from '@/lib/icons';
import type { BaseSettingsProps } from '@/types/settings';

const KEYS = 'settings.resident_notebook';

export default function ResidentNotebookSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const { notebook, absent, failed, refreshing, refetch } = useResidentNotebook();

  // No model lives here any more: the pane says that the section is absent.
  if (absent) return null;

  let body: ReactNode;
  if (notebook !== undefined && notebook.notes.length > 0) {
    body = (
      <>
        <p className="text-sm text-muted-foreground tabular-nums">
          {t(`${KEYS}.size`, {
            size: formatNumber(notebook.size, languageOf(lng)),
            limit: formatNumber(notebook.limit, languageOf(lng)),
          })}
        </p>
        <ol
          aria-label={t(`${KEYS}.title`)}
          className="max-w-reading list-decimal space-y-3 pl-8 text-sm marker:text-muted-foreground marker:tabular-nums"
        >
          {notebook.notes.map(note => (
            <li
              key={note.number}
              value={note.number}
              className="pl-1 leading-relaxed whitespace-pre-wrap break-words"
            >
              {note.text}
            </li>
          ))}
        </ol>
      </>
    );
  } else if (notebook !== undefined) {
    body = <EmptyState icon={NotebookText} description={t(`${KEYS}.empty`)} />;
  } else if (failed) {
    body = (
      <div className="flex flex-col items-center gap-2">
        <EmptyState icon={NotebookText} description={t(`${KEYS}.load_error`)} />
        <RetryButton size="sm" busy={refreshing} onRetry={() => void refetch()}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  } else {
    body = <ListSkeleton label={t('common.loading')} />;
  }

  return (
    <SettingsSection
      value="resident-notebook"
      title={t('settings.resident_notebook.title')}
      description={t('settings.resident_notebook.description')}
      icon={NotebookText}
    >
      <div className="space-y-3" aria-busy={refreshing || undefined}>
        {body}
      </div>
    </SettingsSection>
  );
}
