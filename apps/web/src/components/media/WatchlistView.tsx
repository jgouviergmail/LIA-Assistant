'use client';

/**
 * « My list »: the films the person keeps to watch, newest first, each with when it is
 * next on TV in their country's guide.
 *
 * The list is read by pages, each its own read, and states how many it holds and the
 * ceiling it is held to. A change made anywhere (a poster's bookmark, the film's page)
 * re-reads it in place: a film taken out leaves it, the total stays exact, and the
 * keyboard stays on the list (`useFocusKeeper`). A guide that could not be read says
 * nothing of a film's broadcasts, never « not on TV ».
 */

import { useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { RetryButton } from '@/components/ui/retry-button';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { useWatchlist } from '@/hooks/useMedia';
import { Bookmark, CalendarClock, RefreshCw } from '@/lib/icons';
import { languageOf } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { guideTime, guideUntil } from '@/lib/media/format';
import type { WatchlistItem } from '@/types/media';
import { PosterRow, ReleaseLine } from './CinemaFilmCard';
import type { FilmPreview } from './CinemaFilmDialog';
import { useArrivingPageFocus } from './use-arriving-page-focus';
import type { WatchlistWriter } from './use-watchlist-writer';

/** How many posters of the first page load at once (the first two rows on a wide screen). */
const EAGER_POSTERS = 12;

/** What the film's page shows at once, before its whole read. */
export function previewOf(item: WatchlistItem): FilmPreview {
  return {
    tmdb_id: item.tmdb_id,
    title: item.title,
    original_title: item.original_title,
    poster_url: item.poster_url,
  };
}

/** When the film is next on TV, on its guide's clock; « none » only when read whole. */
function NextAiring({
  item,
  zone,
  coveredUntil,
}: {
  item: WatchlistItem;
  zone: string | null;
  coveredUntil: string | null;
}) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const next = item.next_airing;
  if (next) {
    const start = next.broadcast.start_at;
    return (
      <span className="inline-flex items-start gap-1.5">
        <CalendarClock className="mt-px h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
        <span>
          {t('media.cinema.film.airing', {
            channel: next.channel.name,
            day: formatDate(start, lang, {
              weekday: 'short',
              day: 'numeric',
              month: 'short',
              ...(zone ? { timeZone: zone } : {}),
            }),
            time: guideTime(start, lang, zone),
          })}
        </span>
      </span>
    );
  }
  if (item.airings_total === 0 && coveredUntil) {
    return (
      <span className="text-muted-foreground">
        {t('media.cinema.film.on_tv_none', { when: guideUntil(coveredUntil, lang, zone) })}
      </span>
    );
  }
  return null;
}

function KeptPosters({
  items,
  zone,
  coveredUntil,
  eager,
  writer,
  onOpen,
}: {
  items: WatchlistItem[];
  zone: string | null;
  coveredUntil: string | null;
  eager: boolean;
  writer: WatchlistWriter;
  onOpen: (film: FilmPreview) => void;
}) {
  return (
    <>
      {items.map((item, index) => (
        <PosterRow
          key={item.tmdb_id}
          tmdbId={item.tmdb_id}
          title={item.title}
          posterUrl={item.poster_url}
          eager={eager && index < EAGER_POSTERS}
          onOpen={() => onOpen(previewOf(item))}
          writer={writer}
        >
          <ReleaseLine date={item.release_date} />
          <p className="text-xs">
            <NextAiring item={item} zone={zone} coveredUntil={coveredUntil} />
          </p>
        </PosterRow>
      ))}
    </>
  );
}

function SliceFailure({ retrying, onRetry }: { retrying: boolean; onRetry: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="col-span-full flex flex-wrap items-center justify-between gap-2 rounded-surface border bg-card p-3 text-sm">
      <span>{t('media.watchlist.error_title')}</span>
      <RetryButton size="sm" busy={retrying} onRetry={onRetry}>
        <RefreshCw className="h-4 w-4" aria-hidden="true" />
        {t('media.cinema.states.retry')}
      </RetryButton>
    </div>
  );
}

/** A later page of the list, its own read (re-read in place on each change). */
function WatchlistSlice({
  offset,
  writer,
  onOpen,
  skeleton,
}: {
  offset: number;
  writer: WatchlistWriter;
  onOpen: (film: FilmPreview) => void;
  skeleton: ReactNode;
}) {
  const slice = useWatchlist(offset, writer.version);
  useArrivingPageFocus(slice.data?.items[0]?.tmdb_id ?? null);
  if (slice.error) {
    return (
      <SliceFailure
        retrying={slice.loading || slice.refreshing}
        onRetry={() => void slice.refetch()}
      />
    );
  }
  if (slice.loading || !slice.data) return <>{skeleton}</>;
  return (
    <KeptPosters
      items={slice.data.items}
      zone={slice.data.zone}
      coveredUntil={slice.data.covered_until}
      eager={false}
      writer={writer}
      onOpen={onOpen}
    />
  );
}

interface WatchlistViewProps {
  writer: WatchlistWriter;
  /** The grid's classes, shared with the cinema's posters. */
  grid: string;
  /** What stands for posters while a page is read. */
  skeleton: (count: number) => ReactNode;
  onOpen: (film: FilmPreview) => void;
  /** Leaves the empty list for the films at the cinema. */
  onBrowse: () => void;
}

export function WatchlistView({ writer, grid, skeleton, onOpen, onBrowse }: WatchlistViewProps) {
  const { t } = useTranslation();
  const first = useWatchlist(0, writer.version);
  const [more, setMore] = useState(0);
  // One region for every state, kept by the component whose reads move the posters: the
  // keeper checks after ITS commits, and the last film taken out leaves the empty list's
  // way back to the cinema in its place.
  const region = useRef<HTMLDivElement>(null);
  useFocusKeeper(region, {
    fallbacks: () => [region.current?.querySelector<HTMLElement>('button')],
  });
  const page = first.data;

  const content = (): ReactNode => {
    if (page === undefined && first.loading) {
      return (
        <div className={grid} aria-hidden="true">
          {skeleton(12)}
        </div>
      );
    }
    if (!page) {
      return (
        <EmptyState
          variant="page"
          icon={Bookmark}
          title={t('media.watchlist.error_title')}
          description={t('media.cinema.states.error')}
          action={{
            label: t('media.cinema.states.retry'),
            icon: RefreshCw,
            onClick: () => void first.refetch(),
            busy: first.loading || first.refreshing,
          }}
        />
      );
    }
    if (page.total === 0) {
      return (
        <EmptyState
          reason="no-data"
          icon={Bookmark}
          title={t('media.watchlist.empty_title')}
          description={t('media.watchlist.empty')}
          action={{ label: t('media.watchlist.browse'), onClick: onBrowse }}
        />
      );
    }
    // The pages asked beyond the first, never past what the list now holds.
    const extraPages = Math.min(more, Math.ceil(page.total / page.limit) - 1);
    const shown = Math.min(page.total, page.limit * (extraPages + 1));
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {t('media.watchlist.count', { count: page.total, max: page.watchlist_max })}
        </p>
        {first.error ? (
          <SliceFailure
            retrying={first.loading || first.refreshing}
            onRetry={() => void first.refetch()}
          />
        ) : null}
        <div className={grid}>
          <KeptPosters
            items={page.items}
            zone={page.zone}
            coveredUntil={page.covered_until}
            eager
            writer={writer}
            onOpen={onOpen}
          />
          {Array.from({ length: extraPages }, (_, index) => (
            <WatchlistSlice
              key={index}
              offset={(index + 1) * page.limit}
              writer={writer}
              onOpen={onOpen}
              skeleton={skeleton(6)}
            />
          ))}
        </div>
        {shown < page.total ? (
          <div className="flex justify-center">
            <Button variant="outline" onClick={() => setMore(extraPages + 1)}>
              {t('media.cinema.more_films', { shown, total: page.total })}
            </Button>
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <div ref={region} aria-busy={first.loading || first.refreshing}>
      {page === undefined && first.loading ? <LoadingAnnouncement /> : null}
      {content()}
    </div>
  );
}
