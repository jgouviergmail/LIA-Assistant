'use client';

/** One saved-work presentation, independent of the Cinema/Stream persistence scope. */
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import type { WorkSnapshot } from '@/types/media-stream';
import { workKey } from '@/types/media-stream';
import { PosterRow, ReleaseLine } from './CinemaFilmCard';
import type { WatchlistWriter } from './use-watchlist-writer';

export const SAVED_WORK_GRID = 'grid gap-3 sm:grid-cols-2 xl:grid-cols-3';

export function SavedWorkRow({
  work,
  onOpen,
  eager = false,
  writer = null,
  bookmark,
  scope,
  children,
}: {
  work: WorkSnapshot;
  onOpen: () => void;
  eager?: boolean;
  writer?: WatchlistWriter | null;
  bookmark?: ReactNode;
  /** Where the row stands when a list draws a work twice (under two platforms). */
  scope?: string;
  /** What its list adds under the facts (where a kept work can be watched). */
  children?: ReactNode;
}) {
  const { t } = useTranslation();
  const identity = workKey(work.ref);
  return (
    <PosterRow
      tmdbId={work.ref.tmdb_id}
      identity={writer ? undefined : scope ? `${scope}:${identity}` : identity}
      title={work.title}
      posterUrl={work.poster_url}
      eager={eager}
      onOpen={onOpen}
      writer={writer}
      bookmark={bookmark}
    >
      <p className="text-xs text-muted-foreground">{t(`media.work_kinds.${work.ref.kind}`)}</p>
      <ReleaseLine date={work.release_date} />
      {children}
    </PosterRow>
  );
}
