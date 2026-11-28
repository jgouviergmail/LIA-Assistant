'use client';

/**
 * A film, whole: its picture, its length and genres, when it comes out here,
 * its rating, what it is about, who made it and who is in it, its trailer and
 * its page on TMDB.
 *
 * The list's copy of the film is shown at once (a listing's, or a kept film's, which
 * knows no rating: none is said until the whole read lands); the whole one completes it
 * when its read lands. A synopsis in another language than the reader's says which one
 * it is. Where it airs on TV is its own read, in the person's country's guide: a guide
 * that could not be read says so, never « not on TV ».
 */

import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Skeleton } from '@/components/ui/skeleton';
import { useFilmAirings, useFilmDetail } from '@/hooks/useMedia';
import {
  Briefcase,
  CalendarClock,
  Film,
  Megaphone,
  PlayCircle,
  RefreshCw,
  UserRound,
  Users,
  type LucideIcon,
} from '@/lib/icons';
import { languageOf, type Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { guideTime, guideUntil, longDate, namedLanguage } from '@/lib/media/format';
import { tmdbFilmUrl } from '@/lib/media/links';
import { countriesText } from '@/lib/media/origins';
import { cn } from '@/lib/utils';
import type {
  CinemaFilm,
  CinemaFilmDetail,
  CinemaPerson,
  FilmAirings,
  TvAiring,
} from '@/types/media';
import { FilmRating } from './CinemaFilmCard';
import { ExternalLinkText } from './ExternalLinkText';
import { durationText } from './media-chrome';
import { MEDIA_SHEET, MEDIA_SHEET_BODY, MEDIA_SHEET_HERO } from './media-sheet';
import { MediaImage } from './MediaImage';
import { TranslatableText } from './ai/TranslatableText';
import { WhyWatch } from './ai/WhyWatch';
import type { WatchlistWriter } from './use-watchlist-writer';
import { WatchToggle } from './WatchToggle';

/** A film as a list knows it before its whole read: a listing's copy, or a kept film's. */
export type FilmPreview = Pick<CinemaFilm, 'tmdb_id' | 'title' | 'original_title' | 'poster_url'> &
  Partial<Pick<CinemaFilm, 'backdrop_url' | 'vote_average' | 'vote_count'>>;

interface CinemaFilmDialogProps {
  /** The film asked for, as its list holds it; `null` closes the dialog. */
  film: FilmPreview | null;
  /** The list's writer: the dialog's « To watch » is drawn once the films kept are read. */
  writer: WatchlistWriter | null;
  /** Whether the section's AI is offered: « why watch it » and the translation then. */
  ai?: boolean;
  onClose: () => void;
}

function releaseText(
  t: ReturnType<typeof useTranslation>['t'],
  detail: CinemaFilmDetail,
  lang: Language
): string | null {
  const date = detail.regional_release ?? detail.film.release_date;
  if (!date) return null;
  const key =
    detail.regional_release_kind === 'limited'
      ? 'media.cinema.film.release_limited'
      : 'media.cinema.film.release';
  return t(key, { date: longDate(date, lang) });
}

function Facts({ detail }: { detail: CinemaFilmDetail }) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const facts = [
    detail.runtime_minutes ? durationText(t, detail.runtime_minutes) : null,
    releaseText(t, detail, lang),
    detail.certification
      ? t('media.cinema.film.certification', { value: detail.certification })
      : null,
    // Where it comes from: the countries name themselves, in the reader's language.
    detail.origin_countries.length > 0 ? countriesText(detail.origin_countries, lang) : null,
  ].filter((fact): fact is string => fact !== null);
  return (
    <div className="space-y-2">
      {facts.length > 0 ? (
        <p className="flex flex-wrap gap-x-3 gap-y-1 text-sm text-muted-foreground">
          {facts.map(fact => (
            <span key={fact}>{fact}</span>
          ))}
        </p>
      ) : null}
      {detail.genres.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {detail.genres.map(genre => (
            <Badge key={genre} variant="outline">
              {genre}
            </Badge>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function People({
  title,
  icon: Icon,
  people,
  roles,
}: {
  title: string;
  icon: LucideIcon;
  people: CinemaPerson[];
  roles: boolean;
}) {
  if (people.length === 0) return null;
  return (
    <div className="space-y-2">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {title}
      </h3>
      {/* Two columns at every width: on a phone the sheet is short of height, never of
          names (a long role is cut, the name is not). */}
      <ul className="grid grid-cols-2 gap-x-3 gap-y-2">
        {people.map(person => (
          <li
            key={`${person.name}-${person.role ?? ''}`}
            className="flex min-w-0 items-center gap-2"
          >
            <MediaImage
              src={person.photo_url}
              icon={UserRound}
              className="h-10 w-10 shrink-0 rounded-full"
            />
            <span className="min-w-0 text-sm">
              <span className="block truncate font-medium">{person.name}</span>
              {roles && person.role ? (
                <span className="block truncate text-xs text-muted-foreground">{person.role}</span>
              ) : null}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Overview({ detail, ai }: { detail: CinemaFilmDetail; ai: boolean }) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const text = detail.film.overview;
  if (!text)
    return <p className="text-sm text-muted-foreground">{t('media.cinema.film.no_overview')}</p>;
  const written = detail.overview_language;
  // Both are two-letter codes: TMDB's ISO 639-1, the app's own (`zh` included). A language
  // Intl cannot name is said as another one, never shown as its code (the card says the same).
  const other = written && written !== lang ? namedLanguage(written, lang) : null;
  const note =
    written && written !== lang
      ? other
        ? t('media.cinema.film.overview_language', { language: other })
        : t('media.cinema.film.overview_other_language')
      : null;
  return (
    <TranslatableText
      text={text}
      language={written}
      work={{ film: detail.film.tmdb_id }}
      ai={ai}
      originalNote={note}
    />
  );
}

/** Where the film's own page is: TMDB's, which the section credits. */
function Links({ film }: { film: FilmPreview }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
      <ExternalLinkText href={tmdbFilmUrl(film.tmdb_id)}>
        {t('media.film_on_tmdb')}
      </ExternalLinkText>
    </div>
  );
}

/** The read's answer when it answers THIS film (the previous one lingers in `data`). */
function answerFor(
  read: ReturnType<typeof useFilmDetail>,
  film: FilmPreview
): CinemaFilmDetail | undefined {
  const answer = read.loading || read.error ? undefined : read.data;
  return answer?.film.tmdb_id === film.tmdb_id ? answer : undefined;
}

/**
 * The film's face: its backdrop from edge to edge when it has one, then its poster beside
 * its title. With no backdrop the poster and the title open the sheet, and the title
 * leaves the close control its room.
 */
function Head({ shown }: { shown: FilmPreview }) {
  const { t } = useTranslation();
  const original =
    shown.original_title && shown.original_title !== shown.title ? shown.original_title : null;
  const backdrop = shown.backdrop_url ?? null;
  return (
    <>
      {backdrop ? (
        <MediaImage src={backdrop} icon={Film} eager className={MEDIA_SHEET_HERO} />
      ) : null}
      <div
        className={cn(
          'flex items-start gap-3 px-4 sm:px-6',
          // The poster stands on the backdrop's foot; the title starts UNDER the backdrop.
          backdrop ? '-mt-12' : 'pt-4 sm:pt-6'
        )}
      >
        <MediaImage
          src={shown.poster_url}
          icon={Film}
          eager
          className="relative aspect-[2/3] w-24 shrink-0 rounded-lg border bg-card shadow-[var(--lia-shadow-md)] sm:w-28"
        />
        <DialogHeader className={cn('min-w-0 flex-1 text-left', backdrop && 'pr-0 pt-14')}>
          <DialogTitle className="text-xl leading-snug">{shown.title}</DialogTitle>
          <DialogDescription className={original ? undefined : 'sr-only'}>
            {original ? t('media.cinema.film.original_title', { title: original }) : shown.title}
          </DialogDescription>
        </DialogHeader>
      </div>
    </>
  );
}

/**
 * The decision beside what it rests on: the rating, then « To watch » and the trailer, side
 * by side in reach of a thumb. A kept film's copy knows no rating: none is said before the
 * whole read lands.
 */
function Decision({
  shown,
  detail,
  writer,
}: {
  shown: FilmPreview;
  detail: CinemaFilmDetail | undefined;
  writer: WatchlistWriter | null;
}) {
  const { t } = useTranslation();
  const trailer = detail?.trailer ?? null;
  return (
    <>
      {detail?.tagline ? (
        <p className="text-sm italic text-foreground/80">{detail.tagline}</p>
      ) : null}
      {shown.vote_count !== undefined ? (
        <p className="text-sm">
          <FilmRating
            film={{ vote_average: shown.vote_average ?? null, vote_count: shown.vote_count }}
          />
        </p>
      ) : null}
      {writer || trailer ? (
        <div className="flex flex-wrap items-center gap-2 [&>*]:flex-1 sm:[&>*]:flex-none">
          {writer ? (
            <WatchToggle
              writer={writer}
              tmdbId={shown.tmdb_id}
              title={shown.title}
              shape="labelled"
            />
          ) : null}
          {trailer ? (
            <Button asChild variant="outline">
              <a href={trailer.url} target="_blank" rel="noopener noreferrer">
                <PlayCircle aria-hidden="true" />
                {t(
                  trailer.kind === 'Teaser'
                    ? 'media.cinema.film.teaser'
                    : 'media.cinema.film.trailer'
                )}
                <span className="sr-only">{t('media.cinema.film.opens_youtube')}</span>
              </a>
            </Button>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

/** One broadcast of the film, on its guide's clock: its channel, its day, its hour. */
function airingLine(
  t: ReturnType<typeof useTranslation>['t'],
  airing: TvAiring,
  lang: Language,
  zone: string | null
): string {
  const start = airing.broadcast.start_at;
  return t('media.cinema.film.airing', {
    channel: airing.channel.name,
    day: formatDate(start, lang, {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      ...(zone ? { timeZone: zone } : {}),
    }),
    time: guideTime(start, lang, zone),
  });
}

/** The answer of the airings read when it answers THIS film (the previous one lingers). */
function airingsFor(
  read: ReturnType<typeof useFilmAirings>,
  tmdbId: number
): FilmAirings | undefined {
  const answer = read.loading || read.error ? undefined : read.data;
  return answer?.tmdb_id === tmdbId ? answer : undefined;
}

function AiringsBody({
  read,
  tmdbId,
}: {
  read: ReturnType<typeof useFilmAirings>;
  tmdbId: number;
}) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  if (read.error) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm">
        <span>{t('media.cinema.film.on_tv_unknown')}</span>
        <RetryButton
          size="sm"
          busy={read.loading || read.refreshing}
          onRetry={() => void read.refetch()}
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          {t('media.cinema.states.retry')}
        </RetryButton>
      </div>
    );
  }
  const answer = airingsFor(read, tmdbId);
  if (!answer) return <Skeleton className="h-4 w-2/3" aria-hidden="true" />;
  if (answer.airings.length === 0) {
    // « None » only when the guide was read whole, until where its days end.
    const until = answer.total === 0 ? answer.covered_until : null;
    return (
      <p className="text-sm text-muted-foreground">
        {until
          ? t('media.cinema.film.on_tv_none', { when: guideUntil(until, lang, answer.zone) })
          : t('media.cinema.film.on_tv_unknown')}
      </p>
    );
  }
  // Not exact while the guide identifies its films: what was found is said, no count.
  const more = answer.total === null ? null : answer.total - answer.airings.length;
  return (
    <>
      <ul className="space-y-1 text-sm tabular-nums">
        {answer.airings.map(airing => (
          <li key={`${airing.channel.source_id}-${airing.broadcast.start_at}`}>
            {airingLine(t, airing, lang, answer.zone)}
          </li>
        ))}
      </ul>
      {more === null || more > 0 ? (
        <p className="text-sm text-muted-foreground">
          {more === null
            ? t('media.cinema.film.on_tv_partial')
            : t('media.cinema.film.airings_more', { count: more })}
        </p>
      ) : null}
    </>
  );
}

/** Where to see the film on TV: its upcoming broadcasts in the person's country's guide. */
function OnTv({ tmdbId }: { tmdbId: number }) {
  const { t } = useTranslation();
  const heading = useId();
  const read = useFilmAirings(tmdbId);
  return (
    <section aria-labelledby={heading} className="space-y-2">
      <h3 id={heading} className="flex items-center gap-2 text-sm font-semibold">
        <CalendarClock className="h-4 w-4 text-primary" aria-hidden="true" />
        {t('media.cinema.film.on_tv')}
      </h3>
      <AiringsBody read={read} tmdbId={tmdbId} />
    </section>
  );
}

/** The whole film's read under way, or the read that failed with its way out. */
function ReadState({ read }: { read: ReturnType<typeof useFilmDetail> }) {
  const { t } = useTranslation();
  if (read.loading) {
    return (
      <div className="space-y-2" aria-hidden="true">
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-5/6" />
        <Skeleton className="h-4 w-2/3" />
      </div>
    );
  }
  if (!read.error) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm">
      <span>{t('media.cinema.states.error_title')}</span>
      <RetryButton
        size="sm"
        busy={read.loading || read.refreshing}
        onRetry={() => void read.refetch()}
      >
        <RefreshCw className="h-4 w-4" aria-hidden="true" />
        {t('media.cinema.states.retry')}
      </RetryButton>
    </div>
  );
}

function Details({ detail, ai }: { detail: CinemaFilmDetail; ai: boolean }) {
  const { t } = useTranslation();
  return (
    <>
      <Facts detail={detail} />
      <Overview detail={detail} ai={ai} />
      {ai ? <WhyWatch work={{ film: detail.film.tmdb_id }} /> : null}
      <People
        title={t('media.cinema.film.directors')}
        icon={Megaphone}
        people={detail.directors}
        roles={false}
      />
      <People
        title={t('media.cinema.film.producers')}
        icon={Briefcase}
        people={detail.producers}
        roles={false}
      />
      <People title={t('media.cinema.film.cast')} icon={Users} people={detail.cast} roles />
    </>
  );
}

function Body({
  film,
  writer,
  ai,
}: {
  film: FilmPreview;
  writer: WatchlistWriter | null;
  ai: boolean;
}) {
  const read = useFilmDetail(film.tmdb_id);
  const detail = answerFor(read, film);
  const shown: FilmPreview = detail?.film ?? film;
  return (
    <>
      <Head shown={shown} />
      <div className={MEDIA_SHEET_BODY}>
        <Decision shown={shown} detail={detail} writer={writer} />
        <ReadState read={read} />
        <OnTv tmdbId={film.tmdb_id} />
        {detail ? <Details detail={detail} ai={ai} /> : null}
        <Links film={shown} />
      </div>
    </>
  );
}

export function CinemaFilmDialog({ film, writer, ai = false, onClose }: CinemaFilmDialogProps) {
  return (
    <Dialog open={film !== null} onOpenChange={open => (open ? undefined : onClose())}>
      <DialogContent className={MEDIA_SHEET}>
        {film ? <Body key={film.tmdb_id} film={film} writer={writer} ai={ai} /> : null}
      </DialogContent>
    </Dialog>
  );
}
