'use client';

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/badge';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { useConfirm } from '@/components/ui/use-confirm';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import { useAuth } from '@/hooks/useAuth';
import { RefreshCw, Pause, Play, Pencil, Trash2, Globe } from '@/lib/icons';
import { formatDate, formatNumber } from '@/lib/format';
import { languageOf } from '@/i18n/settings';
import { generateUUID } from '@/lib/utils';
import type { BadgeTone } from '@/lib/status-tone';
import type { NewsSource, NewsSourcePatch, NewsSourceState } from '@/types/news';
import { NewsError } from '../NewsError';

/**
 * What a source's last reading says, as a tone: fine, waiting for its first reading, slowed,
 * or refused. A source read without an article is a plain fact, neither a success nor a fault.
 */
const SOURCE_TONES: Record<NewsSourceState, BadgeTone> = {
  healthy: 'success',
  empty: 'outline',
  unread: 'info',
  degraded: 'warning',
  blocked: 'destructive',
  unsupported: 'destructive',
  expired: 'destructive',
};

export function NewsSourceRow({
  source,
  open,
  onEdit,
  onReplace,
  onRefused,
  onRemoved,
}: {
  source: NewsSource;
  open: boolean;
  onEdit: () => void;
  onReplace: () => void;
  onRefused: () => Promise<boolean>;
  onRemoved: () => void;
}) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const instant = (date: string) =>
    formatDate(date, languageOf(i18n.language), {
      dateStyle: 'medium',
      timeStyle: 'short',
      timeZone: user?.timezone ?? undefined,
    });
  const { confirm, confirmDialog } = useConfirm();
  const patch = useNewsMutation<{ expected_version: number; patch: NewsSourcePatch }, NewsSource>(
    'PATCH'
  );
  const remove = useNewsMutation<never, void>('DELETE');
  const refresh = useNewsMutation<{ command_id: string }, NewsSource>('POST');
  const [refreshCommand, setRefreshCommand] = useState(generateUUID);
  const busy = patch.loading || remove.loading || refresh.loading;
  const label = (key: string) => t(`news.sources.${key}`, { name: source.label });
  const actions: RowAction[] = [
    { key: 'edit', label: label('edit'), icon: Pencil, onSelect: onEdit, disabled: busy },
    {
      key: 'pause',
      label: label(source.paused ? 'resume' : 'pause'),
      icon: source.paused ? Play : Pause,
      onSelect: () => {
        void (async () => {
          if (busy) return;
          const result = await patch.run(`/news/sources/${source.id}`, {
            expected_version: source.version,
            patch: { paused: !source.paused },
          });
          if (!result) await onRefused();
        })();
      },
      loading: patch.loading,
      disabled: busy,
    },
    {
      key: 'remove',
      label: label('remove'),
      icon: Trash2,
      tone: 'destructive',
      loading: remove.loading,
      disabled: busy,
      onSelect: () => {
        void (async () => {
          if (
            busy ||
            !(await confirm({ title: label('remove'), description: t('news.sources.remove_help') }))
          )
            return;
          const result = await remove.run(`/news/sources/${source.id}`, undefined, {
            params: { expected_version: source.version },
          });
          if (result) onRemoved();
          else await onRefused();
        })();
      },
    },
  ];
  if (open)
    actions.unshift(
      {
        key: 'refresh',
        label: label('refresh'),
        icon: RefreshCw,
        loading: refresh.loading,
        disabled: busy || source.refresh_requested_at !== null,
        onSelect: () => {
          void (async () => {
            if (busy) return;
            const result = await refresh.run(`/news/sources/${source.id}/refresh`, {
              command_id: refreshCommand,
            });
            if (result) setRefreshCommand(generateUUID());
          })();
        },
      },
      {
        key: 'replace',
        label: label('replace_named'),
        icon: Globe,
        onSelect: onReplace,
        disabled: busy,
      }
    );
  return (
    <div className="space-y-1.5 rounded-lg border bg-card p-3" aria-busy={busy}>
      <div className="flex min-w-0 items-start justify-between gap-2">
        <div className="min-w-0 space-y-1">
          <p className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            <span className="min-w-0 break-words font-medium [overflow-wrap:anywhere]">
              {source.label}
            </span>
            <Badge variant={source.paused ? 'secondary' : SOURCE_TONES[source.state]} size="sm">
              {source.paused ? t('news.sources.paused') : t(`news.source_states.${source.state}`)}
            </Badge>
          </p>
          <p className="break-words text-xs text-muted-foreground [overflow-wrap:anywhere]">
            {source.url}
          </p>
        </div>
        <RowActions
          actions={actions}
          menuLabel={t('news.sources.row_actions', { name: source.label })}
        />
      </div>
      <p className="text-xs text-muted-foreground">
        {t('news.sources.article_count', {
          count: source.article_count,
          number: formatNumber(source.article_count, languageOf(i18n.language)),
        })}
        {' · '}
        {source.last_success_at
          ? t('news.sources.last_success', { date: instant(source.last_success_at) })
          : t('news.sources.never_read')}
      </p>
      {source.refresh_requested_at ? (
        <p role="status" className="text-xs text-muted-foreground">
          {t('news.sources.refresh_queued')}
        </p>
      ) : null}
      {source.retry_at ? (
        <p className="text-xs text-muted-foreground">
          {t('news.sources.retry_at', { date: instant(source.retry_at) })}
        </p>
      ) : null}
      <NewsError error={patch.error ?? remove.error ?? refresh.error} />
      {confirmDialog}
    </div>
  );
}
