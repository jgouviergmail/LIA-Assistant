'use client';

import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { EmptyState } from '@/components/ui/empty-state';
import { RetryButton } from '@/components/ui/retry-button';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { Search } from '@/lib/icons';
import type { useStreamTitleSearch } from '@/hooks/useMediaStream';
import { workKey, type WorkSnapshot } from '@/types/media-stream';
import { streamStateKey } from './StreamListing';
import { POSTER_GRID } from './poster-layout';
import { StreamWorkCard } from './StreamWorkCard';

export function StreamTitleSearch({
  read,
  onOpen,
}: {
  read: ReturnType<typeof useStreamTitleSearch>;
  onOpen: (work: WorkSnapshot) => void;
}) {
  const { t } = useTranslation();
  if (!read.requested) return null;
  return (
    <section className="space-y-3" aria-label={t('media.stream.search_label')}>
      <Button
        variant="ghost"
        size="sm"
        onClick={read.clear}
        {...focusKeyProps('stream-search', 'close')}
      >
        {t('media.stream.search_close')}
      </Button>
      <p className="text-sm text-muted-foreground">{t('media.stream.search_scope')}</p>
      <SearchStatus read={read} />
      {read.data?.result ? (
        <>
          {read.data.result.works.length ? (
            <p className="text-xs text-muted-foreground">
              {t(read.fresh ? 'media.stream.fresh' : 'media.stream.stale')}
            </p>
          ) : null}
          <SearchWorks result={read.data.result} onOpen={onOpen} />
        </>
      ) : null}
    </section>
  );
}

function SearchStatus({ read }: { read: ReturnType<typeof useStreamTitleSearch> }) {
  const { t } = useTranslation();
  if (read.error)
    return (
      <InfoBox variant="error" role="status" className="text-sm">
        {t('media.stream.states.error')}
        <RetryButton size="sm" busy={read.refreshing} onRetry={() => void read.refetch()}>
          {t('media.cinema.states.retry')}
        </RetryButton>
      </InfoBox>
    );
  const state = read.data?.state;
  const waiting = state?.status === 'queued' || state?.status === 'running';
  if (read.loading || waiting)
    return (
      <InfoBox role="status" className="text-sm">
        {t(
          read.pollingExhausted ? 'media.stream.states.wait_ended' : 'media.stream.states.preparing'
        )}
      </InfoBox>
    );
  if (state && state.status !== 'succeeded')
    return (
      <InfoBox role="status" className="text-sm">
        {t(streamStateKey(state.reason))}
      </InfoBox>
    );
  if (read.data?.reason)
    return (
      <InfoBox role="status" className="text-sm">
        {t(streamStateKey(read.data.reason))}
      </InfoBox>
    );
  return null;
}

function SearchWorks({
  result,
  onOpen,
}: {
  result: NonNullable<import('@/types/media-stream').StreamSearch['result']>;
  onOpen: (work: WorkSnapshot) => void;
}) {
  const { t } = useTranslation();
  return (
    <>
      {result.truncated ? (
        <p className="text-xs text-muted-foreground">
          {t('media.stream.search_cut', { count: result.examined })}
        </p>
      ) : null}
      {result.offer_failures.length || result.failed_sources.length ? (
        <p role="status" className="text-sm">
          {t('media.stream.states.partial')}
        </p>
      ) : null}
      {result.works.length === 0 ? (
        <EmptyState reason="no-match" icon={Search} description={t('media.stream.states.empty')} />
      ) : null}
      <div className={POSTER_GRID}>
        {result.works.map(work => (
          <StreamWorkCard key={workKey(work.ref)} work={work} onOpen={onOpen} />
        ))}
      </div>
    </>
  );
}
