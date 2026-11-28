'use client';

/**
 * A film on its poster: the cinema's listing and the person's list.
 *
 * The poster carries what a glance needs: what TMDB's members gave the film, on the
 * poster's foot, and the bookmark that keeps it, in its corner. Under it, the title — the
 * card's way in, a button stretched over the card — and the lines its list adds (when it
 * comes out, when it is next on TV). Three posters hold a phone's width, so a screen
 * shows a shelf of them rather than two.
 */

import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { Film, Star } from '@/lib/icons';
import { languageOf } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { mediumDate, ratingLabel } from '@/lib/media/format';
import type { CinemaFilm } from '@/types/media';
import { MediaImage } from './MediaImage';
import type { WatchlistWriter } from './use-watchlist-writer';
import { WatchToggle } from './WatchToggle';

export function FilmRating({ film }: { film: Pick<CinemaFilm, 'vote_average' | 'vote_count'> }) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  if (film.vote_average === null) {
    return (
      <span className="inline-flex min-h-4 items-center text-muted-foreground">
        {t('media.cinema.film.no_rating')}
      </span>
    );
  }
  return (
    <span className="inline-flex min-h-4 flex-wrap items-center gap-x-1.5">
      <Star className="h-3.5 w-3.5 fill-current text-primary" aria-hidden="true" />
      <span className="font-semibold">
        {t('media.cinema.film.rating', { rating: ratingLabel(film.vote_average, lang) })}
      </span>
      <span className="text-muted-foreground">
        {t('media.cinema.film.votes', {
          count: film.vote_count,
          formatted: formatNumber(film.vote_count, lang),
        })}
      </span>
    </span>
  );
}

/** When a film comes out (TMDB's date), on a poster's card. */
export function ReleaseLine({ date }: { date: string | null }) {
  const { t, i18n } = useTranslation();
  if (!date) return null;
  const lang = languageOf(i18n.language);
  return (
    <p className="text-xs text-muted-foreground">
      {t('media.cinema.film.release', { date: mediumDate(date, lang) })}
    </p>
  );
}

/** A film's rating on its poster's foot: the figure a glance reads, its scale said aloud. */
function PosterRating({ rating }: { rating: number }) {
  const { t, i18n } = useTranslation();
  const label = ratingLabel(rating, languageOf(i18n.language));
  return (
    <span className="absolute bottom-1.5 left-1.5 inline-flex items-center gap-1 rounded-lg bg-background/85 px-1.5 py-0.5 text-xs font-semibold tabular-nums shadow-[var(--lia-shadow-sm)] backdrop-blur">
      <Star className="h-3 w-3 fill-current text-primary" aria-hidden="true" />
      <span aria-hidden="true">{label}</span>
      <span className="sr-only">{t('media.cinema.film.rating', { rating: label })}</span>
    </span>
  );
}

interface PosterCardProps {
  tmdbId: number;
  title: string;
  posterUrl: string | null;
  /** What TMDB's members gave it, drawn on the poster; `null` draws nothing. */
  rating?: number | null;
  /** The first posters of a page load at once; the others when scrolled to. */
  eager: boolean;
  onOpen: () => void;
  /** The list's writer: the bookmark is drawn once the films kept are read. */
  writer: WatchlistWriter | null;
  /** The lines under the title. */
  children?: ReactNode;
}

export function PosterCard({
  tmdbId,
  title,
  posterUrl,
  rating = null,
  eager,
  onOpen,
  writer,
  children,
}: PosterCardProps) {
  return (
    <article className="group relative flex min-w-0 flex-col gap-1.5">
      <div className="relative overflow-hidden rounded-surface border bg-card shadow-[var(--lia-shadow-sm)] transition-shadow group-hover:shadow-[var(--lia-shadow-md)]">
        <MediaImage src={posterUrl} icon={Film} eager={eager} className="aspect-[2/3] w-full" />
        {rating !== null ? <PosterRating rating={rating} /> : null}
      </div>
      <div className="flex min-w-0 flex-col gap-0.5 px-0.5">
        <h2 className="line-clamp-2 text-[0.8125rem] font-semibold leading-snug sm:text-sm">
          <button
            type="button"
            onClick={onOpen}
            {...focusKeyProps('film', String(tmdbId))}
            className="text-left after:absolute after:inset-0 after:rounded-surface hover:underline focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-ring"
          >
            {title}
          </button>
        </h2>
        {children}
      </div>
      {writer ? (
        <WatchToggle
          writer={writer}
          tmdbId={tmdbId}
          title={title}
          shape="icon"
          className="absolute right-1.5 top-1.5 z-10"
        />
      ) : null}
    </article>
  );
}

/**
 * A film as a row: its poster flush with the row's edge, then its title and the lines its
 * list adds. The person's own list reads as rows — each film says when it comes out and when
 * it is next on TV, which three narrow posters side by side have no room for.
 */
export function PosterRow({
  tmdbId,
  title,
  posterUrl,
  eager,
  onOpen,
  writer,
  children,
}: Omit<PosterCardProps, 'rating'>) {
  return (
    <article className="relative flex min-w-0 overflow-hidden rounded-surface border bg-card shadow-[var(--lia-shadow-sm)] transition-shadow hover:shadow-[var(--lia-shadow-md)]">
      <div className="relative min-h-[7.5rem] w-20 shrink-0 self-stretch sm:w-24">
        <MediaImage src={posterUrl} icon={Film} eager={eager} className="absolute inset-0" />
      </div>
      {/* The bookmark sits in the row's corner: the words leave it its room. */}
      <div className="flex min-w-0 flex-1 flex-col gap-1 p-3 pr-12">
        <h2 className="line-clamp-2 text-[0.9375rem] font-semibold leading-snug">
          <button
            type="button"
            onClick={onOpen}
            {...focusKeyProps('film', String(tmdbId))}
            className="text-left after:absolute after:inset-0 after:rounded-surface hover:underline focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring"
          >
            {title}
          </button>
        </h2>
        {children}
      </div>
      {writer ? (
        <WatchToggle
          writer={writer}
          tmdbId={tmdbId}
          title={title}
          shape="icon"
          className="absolute right-2 top-2 z-10"
        />
      ) : null}
    </article>
  );
}

interface CinemaFilmCardProps {
  film: CinemaFilm;
  eager: boolean;
  /** Whether its release date is said (a film still to come); a film showing needs none. */
  showRelease?: boolean;
  onOpen: (film: CinemaFilm) => void;
  writer: WatchlistWriter | null;
}

export function CinemaFilmCard({
  film,
  eager,
  showRelease = false,
  onOpen,
  writer,
}: CinemaFilmCardProps) {
  return (
    <PosterCard
      tmdbId={film.tmdb_id}
      title={film.title}
      posterUrl={film.poster_url}
      rating={film.vote_average}
      eager={eager}
      onOpen={() => onOpen(film)}
      writer={writer}
    >
      {showRelease ? <ReleaseLine date={film.release_date} /> : null}
    </PosterCard>
  );
}
