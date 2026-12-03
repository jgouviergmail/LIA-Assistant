'use client';

import { useTranslation } from 'react-i18next';
import { PosterCard, ReleaseLine } from './CinemaFilmCard';
import { useMediaWatchlist } from './MediaWatchlistProvider';
import { PlatformMarks } from './PlatformMark';
import { WatchButton } from './WatchToggle';
import { workKey, type WorkSnapshot, type StreamWork } from '@/types/media-stream';

export function WorkWatchToggle({
  work,
  shape,
  scope,
  className,
}: {
  work: Pick<WorkSnapshot, 'ref' | 'title'>;
  shape: 'icon' | 'labelled';
  /** Where the bookmark stands when a list draws a work twice (under two platforms). */
  scope?: string;
  className?: string;
}) {
  const { writer } = useMediaWatchlist();
  if (!writer.ready) return null;
  return (
    <WatchButton
      kept={writer.has(work.ref)}
      onToggle={() => writer.toggle(work.ref)}
      identity={scope ? `${scope}:${workKey(work.ref)}` : workKey(work.ref)}
      title={work.title}
      shape={shape}
      className={className}
    />
  );
}

export function StreamWorkCard({
  work,
  eager = false,
  scope,
  onOpen,
}: {
  work: WorkSnapshot | StreamWork;
  eager?: boolean;
  /** Where the card stands when a list draws a work twice (under two platforms). */
  scope?: string;
  onOpen: (work: WorkSnapshot) => void;
}) {
  const { t } = useTranslation();
  const rich = 'platforms' in work ? work : null;
  const identity = workKey(work.ref);
  return (
    <PosterCard
      tmdbId={work.ref.tmdb_id}
      identity={scope ? `${scope}:${identity}` : identity}
      title={work.title}
      posterUrl={work.poster_url}
      rating={rich?.vote_average}
      eager={eager}
      onOpen={() => onOpen(work)}
      writer={null}
      bookmark={
        <WorkWatchToggle
          work={work}
          shape="icon"
          scope={scope}
          className="absolute right-1.5 top-1.5 z-10"
        />
      }
    >
      <p className="text-xs text-muted-foreground">{t(`media.work_kinds.${work.ref.kind}`)}</p>
      {/* The work's own release: the source carries no date of arrival on a platform. */}
      <ReleaseLine date={work.release_date} />
      {rich ? <PlatformMarks offers={rich.platforms} logos={rich.provider_logos} /> : null}
      {rich?.supplemental ? (
        <p className="text-xs text-muted-foreground">{t('media.stream.supplemental')}</p>
      ) : null}
    </PosterCard>
  );
}
