'use client';

/** Title matches are independent of the theatrical catalogue and state that scope. */
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import type { useCinemaTitleSearch } from '@/hooks/useMedia';
import { getApiErrorCode, SERVICE_NOT_SET_UP } from '@/lib/api-error';
import { Search } from '@/lib/icons';
import type { CinemaFilm } from '@/types/media';
import { CinemaFilmCard } from './CinemaFilmCard';
import type { WatchlistWriter } from './use-watchlist-writer';
import { POSTER_GRID } from './poster-layout';

export function CinemaTitleResults({
  read,
  onClose,
  onOpen,
  writer,
}: {
  read: ReturnType<typeof useCinemaTitleSearch>;
  onClose: () => void;
  onOpen: (film: CinemaFilm) => void;
  writer: WatchlistWriter;
}) {
  const { t } = useTranslation();
  const unavailable = getApiErrorCode(read.error) === SERVICE_NOT_SET_UP;
  return (
    <section className="space-y-3" aria-label={t('media.cinema.search_label')}>
      <Button
        variant="ghost"
        size="sm"
        onClick={onClose}
        {...focusKeyProps('cinema-search', 'close')}
      >
        {t('media.stream.search_close')}
      </Button>
      <p className="text-sm text-muted-foreground">{t('media.cinema.search_scope')}</p>
      {read.loading ? (
        <>
          <LoadingAnnouncement />
          <div className={POSTER_GRID} aria-hidden="true">
            {Array.from({ length: 6 }, (_, index) => (
              <Skeleton key={index} className="aspect-[2/3] rounded-surface" />
            ))}
          </div>
        </>
      ) : null}
      {read.error ? (
        <InfoBox
          variant="error"
          role="status"
          className="flex flex-wrap items-center gap-2 text-sm"
        >
          <span>
            {t(unavailable ? 'media.cinema.states.unavailable' : 'media.cinema.states.error_title')}
          </span>
          {!unavailable ? (
            <RetryButton size="sm" busy={read.refreshing} onRetry={() => void read.refetch()}>
              {t('media.cinema.states.retry')}
            </RetryButton>
          ) : null}
        </InfoBox>
      ) : read.data && !read.loading ? (
        <>
          {read.data.truncated ? (
            <InfoBox role="status" className="text-sm">
              {t('media.cinema.search_cut', {
                shown: read.data.items.length,
                total: read.data.total,
              })}
            </InfoBox>
          ) : null}
          {read.data.items.length ? (
            <div className={POSTER_GRID}>
              {read.data.items.map((film, index) => (
                <CinemaFilmCard
                  key={film.tmdb_id}
                  film={film}
                  eager={index < 12}
                  showRelease
                  onOpen={onOpen}
                  writer={writer}
                />
              ))}
            </div>
          ) : (
            <EmptyState
              reason="no-match"
              icon={Search}
              description={t('media.cinema.search_empty')}
            />
          )}
        </>
      ) : null}
    </section>
  );
}
