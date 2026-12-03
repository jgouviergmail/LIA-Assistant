'use client';

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { HeadingRule } from '@/components/ui/heading-rule';
import { useWorklist } from '@/hooks/useMediaWorklist';
import { Clapperboard, Ticket } from '@/lib/icons';
import { workKey, type WatchlistScope } from '@/types/media-stream';
import { StreamPager } from './StreamListing';

/** A withdrawn capability keeps its records readable, without a provider request or an act. */
export function MediaRecords() {
  return (
    <div className="space-y-4">
      <RetainedList scope="cinema" />
      <RetainedList scope="stream" />
    </div>
  );
}

function RetainedList({ scope }: { scope: WatchlistScope }) {
  const { t } = useTranslation();
  const [offset, setOffset] = useState(0);
  const read = useWorklist(offset, 0, null, true, scope);
  const page = read.data;
  const heading = `${t(`media.tabs.${scope}`)} · ${t('media.cinema.views.watchlist')}`;
  const Icon = scope === 'cinema' ? Ticket : Clapperboard;
  return (
    <section className="space-y-3" aria-label={heading}>
      <div className="flex items-center gap-2">
        <Icon className="size-5 shrink-0 text-primary" aria-hidden="true" />
        <h2 className="text-base font-semibold">{heading}</h2>
        <HeadingRule />
      </div>
      {read.error ? (
        <div role="status" className="space-y-2">
          <p>{t('media.watchlist.error_title')}</p>
          <RetryButton busy={read.refreshing} onRetry={() => void read.refetch()}>
            {t('media.cinema.states.retry')}
          </RetryButton>
        </div>
      ) : null}
      {read.loading ? (
        <Skeleton className="h-24" />
      ) : page ? (
        <>
          <ul className="divide-y divide-border">
            {page.items.map(work => (
              <li key={workKey(work.ref)} className="py-2">
                <p className="break-words font-medium">{work.title}</p>
                <p className="text-sm text-muted-foreground">
                  {t(`media.stream.kinds.${work.ref.kind}`)}
                </p>
              </li>
            ))}
          </ul>
          {page.total === 0 ? (
            <p>
              {t(scope === 'cinema' ? 'media.watchlist.empty' : 'media.stream.watchlist_empty')}
            </p>
          ) : null}
          <StreamPager
            offset={page.offset}
            length={page.items.length}
            total={page.total}
            onPage={direction => setOffset(Math.max(0, page.offset + direction * page.limit))}
          />
        </>
      ) : null}
    </section>
  );
}
