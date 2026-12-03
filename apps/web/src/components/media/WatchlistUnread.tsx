'use client';

import { useTranslation } from 'react-i18next';
import { RetryButton } from '@/components/ui/retry-button';
import { RefreshCw } from '@/lib/icons';
import { useMediaWatchlist } from './MediaWatchlistProvider';

/**
 * The films kept could not be read: no « To watch » can be trusted, so none is drawn —
 * and that is said, with the way to read them again, never a silent absence.
 */
export function WatchlistUnread() {
  const { ids } = useMediaWatchlist();
  const { t } = useTranslation();
  if (!ids.error || ids.data) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-surface border bg-card p-3 text-sm">
      <span>{t('media.watchlist.error_title')}</span>
      <RetryButton
        size="sm"
        busy={ids.loading || ids.refreshing}
        onRetry={() => void ids.refetch()}
      >
        <RefreshCw className="h-4 w-4" aria-hidden="true" />
        {t('media.cinema.states.retry')}
      </RetryButton>
    </div>
  );
}
