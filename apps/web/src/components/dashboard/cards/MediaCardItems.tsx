'use client';

/** Illustrated previews of the records the briefing already holds; opening reads the full record. */
import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { FilmRating } from '@/components/media/CinemaFilmCard';
import { MediaImage } from '@/components/media/MediaImage';
import { BroadcastFacts, episodeLine } from '@/components/media/TvBroadcastItem';
import { durationText, GENRE_ICONS } from '@/components/media/media-chrome';
import type { Language } from '@/i18n/settings';
import { Film } from '@/lib/icons';
import { airedPercent, guideTime, minutesLeft, ratingLabel } from '@/lib/media/format';
import { cn } from '@/lib/utils';
import type { CinemaFilm, TvBroadcast, TvChannel } from '@/types/media';
import { CardItemRow } from './CardItemRow';

const KEY = 'dashboard.briefing.cards.media';

/** A cached programme keeps its place and focus while its time status advances. */
function BroadcastStatus({ broadcast, nowMs }: { broadcast: TvBroadcast; nowMs: number }) {
  const { t } = useTranslation();
  const percent = airedPercent(broadcast.start_at, broadcast.stop_at, nowMs);
  if (percent !== null) {
    return (
      <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
        <span className="font-semibold text-primary">{t(`${KEY}.on_air`)}</span>
        <span className="text-muted-foreground">
          {t('media.tv.broadcast.remaining', {
            duration: durationText(t, minutesLeft(broadcast.stop_at, nowMs)),
          })}
        </span>
      </span>
    );
  }
  return Date.parse(broadcast.stop_at) <= nowMs ? (
    <span className="text-xs text-muted-foreground">{t(`${KEY}.ended`)}</span>
  ) : null;
}

export function MediaBroadcastRow({
  broadcast,
  channel,
  zone,
  lng,
  href,
  nowMs,
  featured = false,
}: {
  broadcast: TvBroadcast;
  channel: TvChannel;
  zone: string;
  lng: Language;
  href: string;
  nowMs: number;
  featured?: boolean;
}) {
  const { t } = useTranslation();
  const descriptionId = useId();
  const episode = episodeLine(broadcast, t);
  return (
    <CardItemRow
      href={href}
      ariaLabel={t(`${KEY}.open_broadcast`, {
        title: broadcast.title,
        channel: channel.name,
        time: guideTime(broadcast.start_at, lng, zone),
      })}
      descriptionId={descriptionId}
      tooltip={broadcast.title}
      contentClassName="block space-y-2"
    >
      <span
        className={cn(
          'grid items-start gap-3',
          featured
            ? 'grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]'
            : 'grid-cols-[5.5rem_minmax(0,1fr)]'
        )}
      >
        <MediaImage
          src={broadcast.image_url ?? broadcast.film?.poster_url ?? null}
          icon={GENRE_ICONS[broadcast.genre]}
          variant="row"
          className="aspect-video w-full rounded-lg"
        />
        <span className="min-w-0 space-y-1">
          <span className="block text-xs font-medium text-muted-foreground">{channel.name}</span>
          <span
            className={cn(
              'block break-words font-semibold leading-snug',
              featured ? 'text-base' : 'text-sm'
            )}
          >
            {broadcast.title}
          </span>
          {episode ? (
            <span className="line-clamp-2 text-xs text-muted-foreground">{episode}</span>
          ) : null}
        </span>
      </span>
      <span id={descriptionId} className="block space-y-1.5">
        <BroadcastFacts broadcast={broadcast} zone={zone} />
        <BroadcastStatus broadcast={broadcast} nowMs={nowMs} />
        {broadcast.synopsis ? (
          <span
            className={cn(
              'block text-xs leading-relaxed text-muted-foreground',
              featured ? 'line-clamp-3' : 'line-clamp-2'
            )}
          >
            {broadcast.synopsis}
          </span>
        ) : null}
      </span>
    </CardItemRow>
  );
}

/** A theatrical release is explicitly separate from television and opens its own record. */
export function MediaFilmRow({
  film,
  lng,
  href,
}: {
  film: CinemaFilm;
  lng: Language;
  href: string;
}) {
  const { t } = useTranslation();
  const descriptionId = useId();
  const rating = film.vote_average !== null ? ratingLabel(film.vote_average, lng) : null;
  return (
    <CardItemRow
      href={href}
      ariaLabel={
        rating === null
          ? t(`${KEY}.open_film`, { title: film.title })
          : t(`${KEY}.open_film_rated`, { title: film.title, rating })
      }
      descriptionId={descriptionId}
      tooltip={film.title}
      contentClassName="grid grid-cols-[4.5rem_minmax(0,1fr)] gap-3"
    >
      <MediaImage src={film.poster_url} icon={Film} className="aspect-[2/3] w-full rounded-lg" />
      <span className="min-w-0 space-y-1.5">
        <span className="block break-words text-sm font-semibold leading-snug">{film.title}</span>
        <span id={descriptionId} className="block space-y-1.5 text-xs">
          <span className="block text-muted-foreground">{t(`${KEY}.cinema_reason`)}</span>
          <FilmRating film={film} />
          {film.overview ? (
            <span className="line-clamp-3 leading-relaxed text-muted-foreground">
              {film.overview}
            </span>
          ) : null}
        </span>
      </span>
    </CardItemRow>
  );
}
